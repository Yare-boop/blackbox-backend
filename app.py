from flask import Flask, request, send_file, jsonify
from flask_cors import CORS
import yt_dlp
import os
import re

app = Flask(__name__)
CORS(app)  # Esto permite que Netlify hable con Render

# Crear carpeta temporal para descargas
os.makedirs('downloads', exist_ok=True)

# ============================================
# ENDPOINT 1: Descargar una sola canción
# ============================================
@app.route('/download', methods=['POST'])
def download_video():
    data = request.json
    url = data.get('url')
    
    if not url:
        return jsonify({'error': 'No se proporcionó ninguna URL'}), 400
    
    # Configuración para descargar solo audio MP3
    ydl_opts = {
        'format': 'bestaudio/best',
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '192',
        }],
        'outtmpl': 'downloads/%(title)s.%(ext)s',
        'quiet': True,
        'no_warnings': True,
    }
    
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            # Obtener el nombre del archivo (puede ser .webm o .m4a antes de convertir)
            filename_base = ydl.prepare_filename(info)
            filename_mp3 = filename_base.replace('.webm', '.mp3').replace('.m4a', '.mp3')
            
            # Enviar el archivo al usuario
            return send_file(
                filename_mp3,
                as_attachment=True,
                download_name=f"{info['title']}.mp3"
            )
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ============================================
# ENDPOINT 2: Descargar playlist completa
# ============================================
@app.route('/playlist', methods=['POST'])
def download_playlist():
    data = request.json
    playlist_url = data.get('playlistUrl')
    
    if not playlist_url:
        return jsonify({'error': 'No se proporcionó ninguna URL de playlist'}), 400
    
    # Configuración para descargar toda la playlist
    ydl_opts = {
        'format': 'bestaudio/best',
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '192',
        }],
        'outtmpl': 'downloads/%(playlist_title)s/%(title)s.%(ext)s',
        'quiet': True,
        'no_warnings': True,
        'ignoreerrors': True,  # Si una canción falla, sigue con las demás
    }
    
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(playlist_url, download=True)
            
            # Contar cuántas canciones se descargaron
            entries = info.get('entries', [])
            count = len([e for e in entries if e is not None])
            
            return jsonify({
                'success': True,
                'count': count,
                'title': info.get('title', 'Playlist'),
                'total': len(entries)
            })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ============================================
# ENDPOINT 3: Verificar que el servidor funciona
# ============================================
@app.route('/ping', methods=['GET'])
def ping():
    return jsonify({'status': 'ok', 'message': 'BlackBox backend funcionando'})

# ============================================
# Iniciar el servidor
# ============================================
if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)