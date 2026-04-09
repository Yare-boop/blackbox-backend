from flask import Flask, request, send_file, jsonify
from flask_cors import CORS
import yt_dlp
import os
import re
import tempfile

app = Flask(__name__)
CORS(app)

# Crear carpeta temporal para descargas
TEMP_DIR = tempfile.mkdtemp()

@app.route('/ping', methods=['GET'])
def ping():
    return jsonify({'status': 'ok', 'message': 'BlackBox backend funcionando'})

@app.route('/download', methods=['POST'])
def download_video():
    data = request.json
    url = data.get('url')
    
    if not url:
        return jsonify({'error': 'No se proporcionó ninguna URL'}), 400
    
    ydl_opts = {
        'format': 'bestaudio/best',
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '192',
        }],
        'outtmpl': os.path.join(TEMP_DIR, '%(title)s.%(ext)s'),
        'quiet': True,
        'no_warnings': True,
    }
    
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename_base = ydl.prepare_filename(info)
            filename_mp3 = filename_base.replace('.webm', '.mp3').replace('.m4a', '.mp3')
            
            return send_file(
                filename_mp3,
                as_attachment=True,
                download_name=f"{info['title']}.mp3"
            )
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/playlist', methods=['POST'])
def download_playlist():
    data = request.json
    playlist_url = data.get('playlistUrl')
    
    if not playlist_url:
        return jsonify({'error': 'No se proporcionó ninguna URL de playlist'}), 400
    
    ydl_opts = {
        'format': 'bestaudio/best',
        'postprocessors': [{
            'key': 'FFmpegExtractAudio',
            'preferredcodec': 'mp3',
            'preferredquality': '192',
        }],
        'outtmpl': os.path.join(TEMP_DIR, '%(playlist_title)s/%(title)s.%(ext)s'),
        'quiet': True,
        'no_warnings': True,
        'ignoreerrors': True,
        'extract_flat': 'in_playlist',
    }
    
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            # Primero obtener la información de la playlist
            info = ydl.extract_info(playlist_url, download=False)
            
            entries = info.get('entries', [])
            total = len(entries)
            
            # Descargar cada canción
            downloaded = 0
            for entry in entries:
                if entry is None:
                    continue
                try:
                    video_url = f"https://www.youtube.com/watch?v={entry['id']}"
                    ydl_opts_dl = {
                        'format': 'bestaudio/best',
                        'postprocessors': [{
                            'key': 'FFmpegExtractAudio',
                            'preferredcodec': 'mp3',
                            'preferredquality': '192',
                        }],
                        'outtmpl': os.path.join(TEMP_DIR, '%(title)s.%(ext)s'),
                        'quiet': True,
                        'no_warnings': True,
                    }
                    with yt_dlp.YoutubeDL(ydl_opts_dl) as ydl_dl:
                        ydl_dl.extract_info(video_url, download=True)
                        downloaded += 1
                except Exception as e:
                    print(f"Error descargando {entry.get('title', 'desconocido')}: {e}")
                    continue
            
            return jsonify({
                'success': True,
                'count': downloaded,
                'title': info.get('title', 'Playlist'),
                'total': total
            })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    os.makedirs(TEMP_DIR, exist_ok=True)
    app.run(host='0.0.0.0', port=5000)