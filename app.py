from flask import Flask, request, send_file, jsonify, Response, stream_with_context
from flask_cors import CORS
import yt_dlp
import os
import re
import tempfile
import threading
import time

app = Flask(__name__)

# Permitir CORS desde cualquier origen (Netlify + localhost)
CORS(app, resources={r"/*": {"origins": "*"}})

TEMP_DIR = tempfile.mkdtemp()

# Limpiar archivos viejos cada 10 minutos
def cleanup_temp():
    while True:
        time.sleep(600)
        try:
            for f in os.listdir(TEMP_DIR):
                fp = os.path.join(TEMP_DIR, f)
                if os.path.isfile(fp) and time.time() - os.path.getmtime(fp) > 300:
                    os.remove(fp)
        except Exception:
            pass

threading.Thread(target=cleanup_temp, daemon=True).start()


# ──────────────────────────────────────────────
#  HEALTH CHECK
# ──────────────────────────────────────────────
@app.route('/ping', methods=['GET'])
def ping():
    return jsonify({'status': 'ok', 'message': 'BlackBox backend activo ⚫'})


# ──────────────────────────────────────────────
#  DESCARGAR UNA CANCIÓN → stream al browser
# ──────────────────────────────────────────────
@app.route('/download', methods=['POST'])
def download_song():
    data = request.json or {}
    url  = data.get('url', '').strip()

    if not url:
        return jsonify({'error': 'No se proporcionó URL'}), 400

    # Carpeta única por request para evitar colisiones
    req_dir = tempfile.mkdtemp(dir=TEMP_DIR)

    def make_ydl_opts(output_dir):
        return {
            'format': 'bestaudio/best',
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192',
            }],
            'outtmpl': os.path.join(output_dir, '%(title)s.%(ext)s'),
            'quiet': True,
            'no_warnings': True,
            'noplaylist': True,
            # ── Bypass de restricciones ──────────────────────
            'age_limit': 99,               # ignorar límite de edad
            'no_check_certificate': True,  # no validar SSL
            'nocheckcertificate': True,
            # Simular un usuario real para evitar bloqueos
            'http_headers': {
                'User-Agent': (
                    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                    'AppleWebKit/537.36 (KHTML, like Gecko) '
                    'Chrome/120.0.0.0 Safari/537.36'
                ),
                'Accept-Language': 'en-US,en;q=0.9',
            },
            # Usar la API interna de YouTube (evita muchas restricciones)
            'extractor_args': {
                'youtube': {
                    'player_client': ['android', 'web'],
                    'skip': ['hls', 'dash'],
                }
            },
            'socket_timeout': 60,
        }

    try:
        opts = make_ydl_opts(req_dir)
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            title = info.get('title', 'cancion')

        # Buscar el .mp3 generado (el nombre puede tener caracteres especiales)
        mp3_file = None
        for f in os.listdir(req_dir):
            if f.endswith('.mp3'):
                mp3_file = os.path.join(req_dir, f)
                break

        # Si no hay .mp3 buscar cualquier audio
        if not mp3_file:
            for f in os.listdir(req_dir):
                if any(f.endswith(ext) for ext in ['.m4a', '.ogg', '.opus', '.webm']):
                    mp3_file = os.path.join(req_dir, f)
                    break

        if not mp3_file or not os.path.exists(mp3_file):
            return jsonify({'error': 'No se pudo generar el archivo de audio'}), 500

        safe_title = re.sub(r'[^\w\s\-áéíóúÁÉÍÓÚñÑ]', '', title)[:80].strip() or 'cancion'

        response = send_file(
            mp3_file,
            mimetype='audio/mpeg',
            as_attachment=True,
            download_name=f"{safe_title}.mp3"
        )
        response.headers['X-Song-Title'] = safe_title
        response.headers['Access-Control-Expose-Headers'] = 'X-Song-Title'
        return response

    except Exception as e:
        error_msg = str(e)
        print(f"[ERROR /download] {url} → {error_msg[:300]}")
        if 'Video unavailable' in error_msg or 'Private' in error_msg:
            return jsonify({'error': 'Video no disponible o privado'}), 400
        if 'not available in your country' in error_msg.lower():
            return jsonify({'error': 'Video no disponible en esta región'}), 400
        if 'ffmpeg' in error_msg.lower():
            return jsonify({'error': 'Error de conversión (ffmpeg). Reintentando podría funcionar.'}), 500
        return jsonify({'error': error_msg[:200]}), 500


# ──────────────────────────────────────────────
#  OBTENER INFO DE PLAYLIST (sin descargar)
# ──────────────────────────────────────────────
@app.route('/playlist-info', methods=['POST'])
def playlist_info():
    data = request.json or {}
    url  = data.get('url', '').strip()

    if not url:
        return jsonify({'error': 'No se proporcionó URL'}), 400

    ydl_opts = {
        'quiet': True,
        'no_warnings': True,
        'extract_flat': True,
        'skip_download': True,
        'age_limit': 99,
        'no_check_certificate': True,
        'http_headers': {
            'User-Agent': (
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                'AppleWebKit/537.36 (KHTML, like Gecko) '
                'Chrome/120.0.0.0 Safari/537.36'
            ),
        },
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)

        entries = info.get('entries', [])
        # Puede ser un solo video
        if not entries and info.get('id'):
            entries = [info]

        songs = []
        for e in entries:
            if e is None:
                continue
            vid_id = e.get('id') or e.get('url', '')
            if not vid_id:
                continue
            vid_url = f"https://www.youtube.com/watch?v={vid_id}" if len(vid_id) == 11 else e.get('url', vid_id)
            songs.append({
                'id':    vid_id,
                'title': e.get('title', 'Sin título'),
                'url':   vid_url,
                'duration': e.get('duration', 0),
            })

        return jsonify({
            'name':  info.get('title', 'Playlist'),
            'total': len(songs),
            'songs': songs,
        })

    except Exception as e:
        error_msg = str(e)
        if 'Private' in error_msg or 'unavailable' in error_msg.lower():
            return jsonify({'error': 'Playlist privada o no disponible'}), 400
        return jsonify({'error': error_msg[:200]}), 500


# ──────────────────────────────────────────────
#  MAIN
# ──────────────────────────────────────────────
if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
