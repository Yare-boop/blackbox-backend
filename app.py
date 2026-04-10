from flask import Flask, request, send_file, jsonify
from flask_cors import CORS
import yt_dlp
import os
import re
import tempfile
import threading
import time

app = Flask(__name__)
CORS(app, resources={r"/*": {"origins": "*"}})

TEMP_DIR = tempfile.mkdtemp()

# ── Cookies: se leen de variable de entorno YOUTUBE_COOKIES ──────────────
COOKIES_FILE = None

def setup_cookies():
    global COOKIES_FILE
    cookies_content = os.environ.get('YOUTUBE_COOKIES', '').strip()
    if cookies_content:
        cf = os.path.join(TEMP_DIR, 'yt_cookies.txt')
        with open(cf, 'w') as f:
            f.write(cookies_content)
        COOKIES_FILE = cf
        print('✅ Cookies de YouTube cargadas')
    else:
        print('⚠️  Sin cookies — algunas descargas pueden fallar')

setup_cookies()

def cleanup_temp():
    while True:
        time.sleep(600)
        try:
            for f in os.listdir(TEMP_DIR):
                fp = os.path.join(TEMP_DIR, f)
                if os.path.isfile(fp) and 'yt_cookies' not in f:
                    if time.time() - os.path.getmtime(fp) > 300:
                        os.remove(fp)
        except Exception:
            pass

threading.Thread(target=cleanup_temp, daemon=True).start()


def make_ydl_opts(output_dir=None, flat=False):
    opts = {
        'quiet': True,
        'no_warnings': True,
        'age_limit': 99,
        'no_check_certificate': True,
        'nocheckcertificate': True,
        'socket_timeout': 60,
        'http_headers': {
            'User-Agent': (
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                'AppleWebKit/537.36 (KHTML, like Gecko) '
                'Chrome/120.0.0.0 Safari/537.36'
            ),
            'Accept-Language': 'en-US,en;q=0.9',
        },
    }
    if COOKIES_FILE and os.path.exists(COOKIES_FILE):
        opts['cookiefile'] = COOKIES_FILE

    if flat:
        opts['extract_flat'] = True
        opts['skip_download'] = True
    else:
        opts['format'] = 'bestaudio/best'
        opts['noplaylist'] = True
        opts['postprocessors'] = [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '192',
        }]
        opts['outtmpl'] = os.path.join(output_dir, '%(title)s.%(ext)s')
        opts['extractor_args'] = {
            'youtube': {
                'player_client': ['android', 'web'],
                'skip': ['hls', 'dash'],
            }
        }
    return opts


@app.route('/ping', methods=['GET'])
def ping():
    return jsonify({
        'status': 'ok',
        'message': 'BlackBox backend activo ⚫',
        'cookies': 'loaded' if COOKIES_FILE else 'missing — add YOUTUBE_COOKIES env var'
    })


@app.route('/download', methods=['POST'])
def download_song():
    data = request.json or {}
    url  = data.get('url', '').strip()
    if not url:
        return jsonify({'error': 'No se proporcionó URL'}), 400

    req_dir = tempfile.mkdtemp(dir=TEMP_DIR)

    try:
        opts = make_ydl_opts(output_dir=req_dir)
        with yt_dlp.YoutubeDL(opts) as ydl:
            info  = ydl.extract_info(url, download=True)
            title = info.get('title', 'cancion')

        audio_file = None
        for ext in ['.mp3', '.m4a', '.ogg', '.opus', '.webm']:
            for f in os.listdir(req_dir):
                if f.endswith(ext):
                    audio_file = os.path.join(req_dir, f)
                    break
            if audio_file:
                break

        if not audio_file:
            return jsonify({'error': 'No se pudo generar el archivo de audio'}), 500

        safe_title = re.sub(r'[^\w\s\-áéíóúÁÉÍÓÚñÑ]', '', title)[:80].strip() or 'cancion'
        response = send_file(audio_file, mimetype='audio/mpeg', as_attachment=True,
                             download_name=f"{safe_title}.mp3")
        response.headers['X-Song-Title'] = safe_title
        response.headers['Access-Control-Expose-Headers'] = 'X-Song-Title'
        return response

    except Exception as e:
        error_msg = str(e)
        print(f"[ERROR /download] {url[:80]} → {error_msg[:300]}")
        if 'Sign in' in error_msg or 'bot' in error_msg.lower():
            return jsonify({'error': 'Falta configurar YOUTUBE_COOKIES en Render'}), 500
        if 'Video unavailable' in error_msg or 'Private' in error_msg:
            return jsonify({'error': 'Video no disponible o privado'}), 400
        if 'not available in your country' in error_msg.lower():
            return jsonify({'error': 'Video no disponible en esta región'}), 400
        return jsonify({'error': error_msg[:200]}), 500


@app.route('/playlist-info', methods=['POST'])
def playlist_info():
    data = request.json or {}
    url  = data.get('url', '').strip()
    if not url:
        return jsonify({'error': 'No se proporcionó URL'}), 400

    try:
        opts = make_ydl_opts(flat=True)
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)

        entries = info.get('entries', [])
        if not entries and info.get('id'):
            entries = [info]

        songs = []
        for e in (entries or []):
            if not e:
                continue
            vid_id = e.get('id') or ''
            if not vid_id:
                continue
            vid_url = (f"https://www.youtube.com/watch?v={vid_id}"
                       if len(vid_id) == 11 else e.get('url', vid_id))
            songs.append({
                'id':       vid_id,
                'title':    e.get('title', 'Sin título'),
                'url':      vid_url,
                'duration': e.get('duration', 0),
            })

        return jsonify({'name': info.get('title', 'Playlist'),
                        'total': len(songs), 'songs': songs})

    except Exception as e:
        error_msg = str(e)
        print(f"[ERROR /playlist-info] → {error_msg[:300]}")
        return jsonify({'error': error_msg[:200]}), 500


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
