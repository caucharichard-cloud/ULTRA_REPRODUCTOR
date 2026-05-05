import streamlit as st
import os
import threading
import socketserver
import http.server
import urllib.parse
import json
import io
from mutagen.mp3 import MP3
from mutagen.id3 import ID3, APIC
from PIL import Image

# Configuración de carpetas locales (Esto simula tu "Almacenamiento de 1 Tera")
MUSIC_DIR = "music_library"
COVERS_DIR = os.path.join(MUSIC_DIR, "covers")
MEDIA_PORT = 8502

st.set_page_config(page_title="Reproductor MP3 Offline", page_icon="🎵", layout="wide")

# Inicializar sistema de archivos
os.makedirs(COVERS_DIR, exist_ok=True)

# 1. SERVIDOR MULTIMEDIA OFFLINE EN SEGUNDO PLANO
# Esto permite la reproducción continua, ecualización en tiempo real y escuchar música suspendido.
def start_media_server():
    class CORSRequestHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=MUSIC_DIR, **kwargs)
        
        def end_headers(self):
            # Necesario para el ecualizador Web Audio API sin bloqueos de seguridad
            self.send_header('Access-Control-Allow-Origin', '*')
            self.send_header('Accept-Ranges', 'bytes')
            super().end_headers()

    with socketserver.TCPServer(("", MEDIA_PORT), CORSRequestHandler) as httpd:
        httpd.serve_forever()

if 'server_started' not in st.session_state:
    threading.Thread(target=start_media_server, daemon=True).start()
    st.session_state.server_started = True

# 2. EXTRACCIÓN DE METADATOS Y PORTADA
def get_metadata(filename):
    file_path = os.path.join(MUSIC_DIR, filename)
    title, artist, cover_filename = filename, "Desconocido", ""
    
    try:
        audio = MP3(file_path, ID3=ID3)
        if audio.tags:
            title = str(audio.tags.get('TIT2', [filename])[0])
            artist = str(audio.tags.get('TPE1', ['Desconocido'])[0])
            
            # Extraer y guardar la portada si existe
            for tag in audio.tags.values():
                if isinstance(tag, APIC):
                    cover_name = f"{filename}.jpg"
                    cover_path = os.path.join(COVERS_DIR, cover_name)
                    if not os.path.exists(cover_path):
                        image = Image.open(io.BytesIO(tag.data))
                        image.thumbnail((512, 512)) # Optimizar tamaño
                        if image.mode != 'RGB':
                            image = image.convert('RGB')
                        image.save(cover_path, "JPEG")
                    cover_filename = cover_name
                    break
    except Exception as e:
        pass # Si falla, usa los datos por defecto
        
    return {
        "filename": urllib.parse.quote(filename),
        "title": title,
        "artist": artist,
        "cover_filename": urllib.parse.quote(cover_filename) if cover_filename else ""
    }

# Sincronizar carpeta local con la sesión de Streamlit
def sync_library():
    if 'library' not in st.session_state:
        st.session_state.library = []
        
    current_files = [f for f in os.listdir(MUSIC_DIR) if f.endswith('.mp3')]
    existing_files = [urllib.parse.unquote(t['filename']) for t in st.session_state.library]
    
    # Agregar nuevos
    for f in current_files:
        if f not in existing_files:
            st.session_state.library.append(get_metadata(f))
            
    # Eliminar borrados
    st.session_state.library = [t for t in st.session_state.library if urllib.parse.unquote(t['filename']) in current_files]

sync_library()

# 3. INTERFAZ GRÁFICA (UI)
st.title("🎵 Reproductor MP3 Offline Pro")
st.markdown("Almacenamiento Local Físico (Soporte hasta 1TB+) | Ecualizador 10 Bandas")

# Barra lateral para configuraciones y subidas
with st.sidebar:
    st.header("⚙️ Controles de Biblioteca")
    uploaded_files = st.file_uploader("Sube tus canciones (MP3)", type=['mp3'], accept_multiple_files=True)
    
    if uploaded_files:
        for file in uploaded_files:
            file_path = os.path.join(MUSIC_DIR, file.name)
            if not os.path.exists(file_path):
                with open(file_path, "wb") as f:
                    f.write(file.getbuffer())
        st.success("¡Canciones guardadas en tu disco!")
        sync_library()
        st.rerun()

    st.divider()
    st.subheader("Modo de Reproducción")
    play_mode = st.radio("Selecciona:", ["En Orden", "Aleatorio"])

# Área Principal: Reproductor y Lista
col_player, col_list = st.columns([1.5, 1])

# --- REPRODUCTOR INTEGRADO CON ECUALIZADOR (JS + Web Audio API) ---
with col_player:
    st.subheader("🎧 Reproductor")
    
    # Inyectamos el reproductor directamente en HTML para que la música no se corte 
    # cuando el usuario interactúe con el resto de la interfaz de Python.
    playlist_json = json.dumps(st.session_state.library)
    
    html_player = f"""
    <div style="background: #1e1e1e; color: white; padding: 25px; border-radius: 20px; font-family: sans-serif; box-shadow: 0 10px 30px rgba(0,0,0,0.5);">
        <div style="display: flex; align-items: center; gap: 20px;">
            <img id="cover-img" src="https://via.placeholder.com/200?text=Subir+Musica" style="width: 150px; height: 150px; border-radius: 15px; object-fit: cover; box-shadow: 0 4px 15px rgba(0,0,0,0.6);">
            <div>
                <h2 id="track-title" style="margin: 0; font-size: 24px; color: #1DB954;">Sin canción</h2>
                <h4 id="track-artist" style="margin: 5px 0 15px 0; color: #b3b3b3; font-weight: normal;">Sube tu música para empezar</h4>
            </div>
        </div>
        
        <audio id="audio-el" crossorigin="anonymous" controls style="width: 100%; margin-top: 20px; border-radius: 10px;"></audio>
        
        <div style="display: flex; justify-content: center; gap: 15px; margin-top: 15px;">
            <button onclick="prev()" style="background: #333; color: white; border: none; padding: 12px 20px; border-radius: 50px; cursor: pointer; font-size: 16px;">⏮️ Anterior</button>
            <button onclick="next()" style="background: #1DB954; color: white; border: none; padding: 12px 20px; border-radius: 50px; cursor: pointer; font-size: 16px; font-weight: bold;">⏭️ Siguiente</button>
        </div>

        <div style="margin-top: 30px; background: #2a2a2a; padding: 20px; border-radius: 15px;">
            <h4 style="margin: 0 0 15px 0; text-align: center; color: #b3b3b3;">🎛️ Ecualizador (10 Bandas)</h4>
            <div style="display: flex; justify-content: space-between; height: 120px;">
                <!-- Generación de 10 bandas de ecualización -->
                {''.join([f'<div style="display: flex; flex-direction: column; align-items: center;"><input type="range" id="eq-{i}" min="-12" max="12" value="0" style="writing-mode: bt-lr; -webkit-appearance: slider-vertical; width: 10px; height: 100px; cursor: pointer;"></div>' for i in range(10)])}
            </div>
            <div style="display: flex; justify-content: space-between; font-size: 11px; color: #888; margin-top: 10px; padding: 0 5px;">
                <span>31</span><span>62</span><span>125</span><span>250</span><span>500</span><span>1k</span><span>2k</span><span>4k</span><span>8k</span><span>16k</span>
            </div>
        </div>
    </div>

    <script>
        const playlist = JSON.parse('{playlist_json}');
        let currentIndex = 0;
        const playMode = '{play_mode}';
        
        let audioCtx;
        let source;
        let filters = [];
        const audio = document.getElementById('audio-el');
        const baseUrl = `http://${{window.location.hostname}}:{MEDIA_PORT}`;

        function initAudio() {{
            if(audioCtx) return;
            // Configurar Web Audio API para el Ecualizador Analógico
            audioCtx = new (window.AudioContext || window.webkitAudioContext)();
            source = audioCtx.createMediaElementSource(audio);
            const freqs = [31.5, 62.5, 125, 250, 500, 1000, 2000, 4000, 8000, 16000];

            filters = freqs.map((freq, i) => {{
                let filter = audioCtx.createBiquadFilter();
                filter.type = 'peaking';
                filter.frequency.value = freq;
                filter.Q.value = 1.41;
                filter.gain.value = document.getElementById(`eq-${{i}}`).value;
                
                // Conectar slider con el filtro
                document.getElementById(`eq-${{i}}`).addEventListener('input', (e) => {{
                    filter.gain.value = e.target.value;
                }});
                return filter;
            }});

            // Conectar la cadena de audio
            source.connect(filters[0]);
            for(let i = 0; i < filters.length - 1; i++) {{
                filters[i].connect(filters[i+1]);
            }}
            filters[filters.length - 1].connect(audioCtx.destination);
        }}

        audio.addEventListener('play', () => {{ initAudio(); }});
        audio.addEventListener('ended', () => {{ next(); }});

        function loadTrack(index) {{
            if (playlist.length === 0) return;
            let track = playlist[index];
            document.getElementById('track-title').innerText = track.title;
            document.getElementById('track-artist').innerText = track.artist;
            
            if (track.cover_filename) {{
                document.getElementById('cover-img').src = `${{baseUrl}}/covers/${{track.cover_filename}}`;
            }} else {{
                document.getElementById('cover-img').src = 'https://via.placeholder.com/200?text=Sin+Portada';
            }}
            
            audio.src = `${{baseUrl}}/${{track.filename}}`;
            audio.play().catch(e => console.log("Esperando interacción del usuario para reproducir"));

            // Configurar MediaSession API (Para la Pantalla de Bloqueo / Suspendido)
            if ('mediaSession' in navigator) {{
                navigator.mediaSession.metadata = new MediaMetadata({{
                    title: track.title,
                    artist: track.artist,
                    artwork: [{{ 
                        src: document.getElementById('cover-img').src, 
                        sizes: '512x512', 
                        type: 'image/jpeg' 
                    }}]
                }});
            }}
        }}

        function next() {{
            if (playlist.length === 0) return;
            if (playMode === 'Aleatorio') {{
                currentIndex = Math.floor(Math.random() * playlist.length);
            }} else {{
                currentIndex = (currentIndex + 1) % playlist.length;
            }}
            loadTrack(currentIndex);
        }}

        function prev() {{
            if (playlist.length === 0) return;
            if (playMode === 'Aleatorio') {{
                currentIndex = Math.floor(Math.random() * playlist.length);
            }} else {{
                currentIndex = (currentIndex - 1 + playlist.length) % playlist.length;
            }}
            loadTrack(currentIndex);
        }}

        // Acciones desde pantalla bloqueada (celular o pc)
        if ('mediaSession' in navigator) {{
            navigator.mediaSession.setActionHandler('play', () => audio.play());
            navigator.mediaSession.setActionHandler('pause', () => audio.pause());
            navigator.mediaSession.setActionHandler('previoustrack', () => prev());
            navigator.mediaSession.setActionHandler('nexttrack', () => next());
        }}

        // Cargar primera canción al inicio
        if(playlist.length > 0) {{
            loadTrack(0);
            audio.pause();
        }}
    </script>
    """
    st.components.v1.html(html_player, height=520)

# --- GESTOR DE LISTA DE REPRODUCCIÓN (MANUAL) ---
with col_list:
    st.subheader("📋 Mi Biblioteca")
    st.caption("Organiza manualmente o elimina")
    
    if not st.session_state.library:
        st.info("Tu biblioteca está vacía. Usa la barra lateral para agregar música.")
    else:
        for i, track in enumerate(st.session_state.library):
            # Tarjeta de canción con controles de orden
            with st.container():
                c1, c2, c3 = st.columns([1, 4, 2])
                c1.markdown(f"**{i+1}.**")
                c2.markdown(f"**{track['title']}**<br><span style='font-size:0.8em; color:gray;'>{track['artist']}</span>", unsafe_allow_html=True)
                
                # Botones de Acción Múltiple
                with c3:
                    sub_c1, sub_c2, sub_c3 = st.columns(3)
                    # Subir
                    if sub_c1.button("⬆️", key=f"up_{i}", help="Subir") and i > 0:
                        st.session_state.library[i], st.session_state.library[i-1] = st.session_state.library[i-1], st.session_state.library[i]
                        st.rerun()
                    # Bajar
                    if sub_c2.button("⬇️", key=f"dw_{i}", help="Bajar") and i < len(st.session_state.library)-1:
                        st.session_state.library[i], st.session_state.library[i+1] = st.session_state.library[i+1], st.session_state.library[i]
                        st.rerun()
                    # Eliminar permanentemente
                    if sub_c3.button("🗑️", key=f"del_{i}", help="Eliminar del disco"):
                        real_filename = urllib.parse.unquote(track['filename'])
                        os.remove(os.path.join(MUSIC_DIR, real_filename))
                        # Eliminar portada huérfana
                        if track['cover_filename']:
                            try:
                                os.remove(os.path.join(COVERS_DIR, urllib.parse.unquote(track['cover_filename'])))
                            except: pass
                        sync_library()
                        st.rerun()
                st.divider()

st.caption("Hecho con ❤️ en Python. El límite de almacenamiento depende de la capacidad física del disco donde se aloja el código.")