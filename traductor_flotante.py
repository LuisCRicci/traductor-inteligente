import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import threading
import time
import json
import os
import requests
import pyttsx3
import pyautogui
import pytesseract
from PIL import Image, ImageGrab
import re
import hashlib
from datetime import datetime, timedelta
import io

class SmartFloatingTranslator:
    def __init__(self):
        self.setup_paths()
        self.setup_dictionaries()
        self.setup_tts()
        self.setup_gui()
        
    def setup_paths(self):
        """Configurar rutas de Tesseract y directorios"""
        pytesseract.pytesseract.tesseract_cmd = r'D:\Tesseract-OCR\tesseract.exe'
        self.data_dir = "translator_data"
        if not os.path.exists(self.data_dir):
            os.makedirs(self.data_dir)
    
    def setup_dictionaries(self):
        """Inicializar diccionarios offline para cada idioma"""
        self.languages = {
            'en': 'Inglés',
            'ru': 'Ruso', 
            'de': 'Alemán',
            'ja': 'Japonés',
            'zh': 'Chino'
        }
        
        self.dictionaries = {}
        for lang_code in self.languages:
            dict_file = os.path.join(self.data_dir, f"dict_{lang_code}_es.json")
            try:
                with open(dict_file, 'r', encoding='utf-8') as f:
                    self.dictionaries[lang_code] = json.load(f)
            except FileNotFoundError:
                self.dictionaries[lang_code] = {}
    
    def setup_tts(self):
        """Configurar síntesis de voz"""
        self.tts_engine = pyttsx3.init()
        
        # Obtener todas las voces disponibles
        self.available_voices = self.tts_engine.getProperty('voices')
        self.voice_options = {}
        self.default_voice_id = None
        
        # Crear diccionario de voces con nombres amigables
        for i, voice in enumerate(self.available_voices):
            # Extraer información de la voz
            voice_name = voice.name
            voice_id = voice.id
            
            # Determinar idioma y género aproximadamente
            lang_info = ""
            gender_info = ""
            
            if 'spanish' in voice_name.lower() or 'es' in voice_id.lower():
                lang_info = " 🇪🇸"
                if not self.default_voice_id:  # Preferir voz en español por defecto
                    self.default_voice_id = voice_id
            elif 'english' in voice_name.lower() or 'en' in voice_id.lower():
                lang_info = " 🇺🇸"
            
            if 'female' in voice_name.lower() or 'woman' in voice_name.lower() or 'zira' in voice_name.lower() or 'helena' in voice_name.lower():
                gender_info = " ♀"
            elif 'male' in voice_name.lower() or 'man' in voice_name.lower() or 'david' in voice_name.lower():
                gender_info = " ♂"
            
            # Crear nombre amigable
            friendly_name = f"{voice_name}{lang_info}{gender_info}"
            self.voice_options[friendly_name] = voice_id
        
        # Si no hay voz en español, usar la primera disponible
        if not self.default_voice_id and self.available_voices:
            self.default_voice_id = self.available_voices[0].id
        
        # Configurar voz por defecto
        if self.default_voice_id:
            self.tts_engine.setProperty('voice', self.default_voice_id)
        
        self.tts_engine.setProperty('rate', 160)
        
        # Control de TTS
        self.is_speaking = False
        self.should_stop_speaking = False
    
    def setup_gui(self):
        """Crear interfaz flotante optimizada"""
        self.root = tk.Tk()
        self.root.title("📚 Traductor Inteligente")
        self.root.geometry("420x580")
        self.root.attributes('-topmost', True)
        self.root.attributes('-alpha', 0.96)
        
        # Variables de control
        self.source_lang = tk.StringVar(value='auto')  # Detección automática
        self.online_mode = tk.BooleanVar(value=True)
        self.auto_speak = tk.BooleanVar(value=True)
        self.reading_speed = tk.IntVar(value=160)
        self.selected_voice = tk.StringVar()
        self.pause_multiplier = tk.DoubleVar(value=1.0)  # Multiplicador de pausas
        
        # Configurar voz por defecto
        if self.voice_options:
            # Buscar voz en español primero
            spanish_voices = [name for name in self.voice_options.keys() if '🇪🇸' in name]
            if spanish_voices:
                self.selected_voice.set(spanish_voices[0])
            else:
                self.selected_voice.set(list(self.voice_options.keys())[0])
        
        # Variables de documento
        self.doc_translation_active = False
        self.doc_translation_paused = False
        self.doc_current_paragraph = 0
        self.doc_total_paragraphs = 0
        self.doc_paragraphs = []
        self.doc_translations = []
        
        self.create_widgets()
        self.test_api_connection()
        
        # Cargar preferencias guardadas
        self.load_voice_preference()
        
        # Actualizar información de voz inicial
        self.update_voice_info()
        
    def create_widgets(self):
        """Crear widgets de la interfaz optimizada"""
        main_frame = ttk.Frame(self.root, padding="12")
        main_frame.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        
        # Header con configuración compacta
        header_frame = ttk.LabelFrame(main_frame, text="⚙️ Configuración", padding="8")
        header_frame.grid(row=0, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0,12))
        
        # Fila 1: Idioma y modo
        config_row1 = ttk.Frame(header_frame)
        config_row1.pack(fill=tk.X, pady=(0,5))
        
        ttk.Label(config_row1, text="Idioma:").pack(side=tk.LEFT)
        lang_combo = ttk.Combobox(config_row1, textvariable=self.source_lang, width=12)
        lang_combo['values'] = ['auto', 'en', 'ru', 'de', 'ja', 'zh']
        lang_combo.pack(side=tk.LEFT, padx=(5,15))
        
        ttk.Checkbutton(config_row1, text="Online", 
                       variable=self.online_mode).pack(side=tk.LEFT, padx=(0,10))
        ttk.Checkbutton(config_row1, text="Auto-leer", 
                       variable=self.auto_speak).pack(side=tk.LEFT)
        
        # Fila 2: Estado de conexión
        self.connection_status = tk.StringVar(value="🔄 Verificando APIs...")
        ttk.Label(header_frame, textvariable=self.connection_status, 
                 foreground='blue').pack(pady=(5,0))
        
        # Fila 3: Configuración de voz y pausas
        voice_frame = ttk.Frame(header_frame)
        voice_frame.pack(fill=tk.X, pady=(8,0))
        
        ttk.Label(voice_frame, text="🎤 Voz:").pack(side=tk.LEFT)
        
        self.voice_combo = ttk.Combobox(voice_frame, textvariable=self.selected_voice, 
                                       width=20, state='readonly')
        if self.voice_options:
            self.voice_combo['values'] = list(self.voice_options.keys())
        self.voice_combo.pack(side=tk.LEFT, padx=(5,5))
        self.voice_combo.bind('<<ComboboxSelected>>', self.on_voice_changed)
        
        # Botón para probar voz
        ttk.Button(voice_frame, text="🔊", 
                  command=self.test_voice).pack(side=tk.LEFT, padx=(0,5))
        
        # Control de pausas
        ttk.Label(voice_frame, text="⏱️ Pausas:").pack(side=tk.LEFT, padx=(10,5))
        self.pause_multiplier = tk.DoubleVar(value=1.0)
        pause_scale = ttk.Scale(voice_frame, from_=0.3, to=2.0, 
                               variable=self.pause_multiplier, orient=tk.HORIZONTAL, length=80)
        pause_scale.pack(side=tk.LEFT, padx=(0,5))
        pause_scale.configure(command=self.update_pause_label)
        
        self.pause_label = ttk.Label(voice_frame, text="1.0x")
        self.pause_label.pack(side=tk.LEFT)
        
        # BOTÓN PRINCIPAL GRANDE
        main_button_frame = ttk.Frame(main_frame)
        main_button_frame.grid(row=1, column=0, columnspan=2, pady=(0,15))
        
        self.main_translate_button = tk.Button(
            main_button_frame,
            text="🔄 TRADUCIR Y LEER 🔊",
            font=('Arial', 14, 'bold'),
            bg='#4CAF50',
            fg='white',
            relief='raised',
            bd=3,
            padx=20,
            pady=15,
            command=self.translate_and_read_clipboard
        )
        self.main_translate_button.pack()
        
        # Botones secundarios
        secondary_frame = ttk.Frame(main_frame)
        secondary_frame.grid(row=2, column=0, columnspan=2, pady=(0,12))
        
        ttk.Button(secondary_frame, text="📄 Traducir Documento", 
                  command=self.translate_document).pack(side=tk.LEFT, padx=(0,5))
        ttk.Button(secondary_frame, text="⏹️ Detener Voz", 
                  command=self.stop_speaking).pack(side=tk.LEFT, padx=(0,5))
        ttk.Button(secondary_frame, text="📊 Stats", 
                  command=self.show_stats).pack(side=tk.LEFT)
        
        # Área de contenido detectado
        ttk.Label(main_frame, text="📋 Contenido detectado:", 
                 font=('Arial', 10, 'bold')).grid(row=3, column=0, sticky=tk.W)
        
        self.content_type_var = tk.StringVar(value="Esperando contenido...")
        ttk.Label(main_frame, textvariable=self.content_type_var, 
                 foreground='gray').grid(row=4, column=0, sticky=tk.W)
        
        self.original_text = tk.Text(main_frame, height=8, width=50, wrap=tk.WORD,
                                   bg='#f8f9fa', relief='sunken', bd=2)
        self.original_text.grid(row=5, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(5,12))
        
        # Área de traducción
        ttk.Label(main_frame, text="🌍 Traducción:", 
                 font=('Arial', 10, 'bold')).grid(row=6, column=0, sticky=tk.W)
        
        self.translation_text = tk.Text(main_frame, height=8, width=50, wrap=tk.WORD,
                                      bg='#e8f5e8', fg='#1a472a', relief='sunken', bd=2,
                                      font=('Arial', 10))
        self.translation_text.grid(row=7, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(5,12))
        
        # Control de velocidad de lectura y pausas
        speed_frame = ttk.Frame(main_frame)
        speed_frame.grid(row=8, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(0,10))
        
        ttk.Label(speed_frame, text="🎵 Velocidad:").pack(side=tk.LEFT)
        speed_scale = ttk.Scale(speed_frame, from_=100, to=250, 
                               variable=self.reading_speed, orient=tk.HORIZONTAL, length=120)
        speed_scale.pack(side=tk.LEFT, padx=(5,5))
        self.speed_label = ttk.Label(speed_frame, text="160 WPM")
        self.speed_label.pack(side=tk.LEFT, padx=(0,15))
        speed_scale.configure(command=self.update_speed_label)
        
        # Información adicional de voz
        self.voice_info_var = tk.StringVar()
        ttk.Label(speed_frame, textvariable=self.voice_info_var, 
                 foreground='gray', font=('Arial', 8)).pack(side=tk.RIGHT)
        
        # Progreso de documento (oculto inicialmente)
        self.doc_frame = ttk.LabelFrame(main_frame, text="📖 Progreso de Documento", padding="8")
        
        self.doc_progress = ttk.Progressbar(self.doc_frame, mode='determinate')
        self.doc_progress.pack(fill=tk.X, pady=(0,8))
        
        doc_control_frame = ttk.Frame(self.doc_frame)
        doc_control_frame.pack(fill=tk.X)
        
        self.pause_button = ttk.Button(doc_control_frame, text="⏸️ Pausar", 
                                      command=self.pause_document, state='disabled')
        self.pause_button.pack(side=tk.LEFT, padx=(0,5))
        
        self.stop_button = ttk.Button(doc_control_frame, text="⏹️ Detener", 
                                     command=self.stop_document, state='disabled')
        self.stop_button.pack(side=tk.LEFT)
        
        # Estado
        self.status_var = tk.StringVar(value="✅ Listo - Copia texto o imagen y presiona 'TRADUCIR Y LEER'")
        status_label = ttk.Label(main_frame, textvariable=self.status_var, 
                                relief=tk.SUNKEN, anchor=tk.W, padding="5")
        status_label.grid(row=10, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(10,0))
        
        # Configurar pesos
        main_frame.columnconfigure(1, weight=1)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
    
    def on_voice_changed(self, event=None):
        """Cambiar voz seleccionada"""
        selected_voice_name = self.selected_voice.get()
        if selected_voice_name in self.voice_options:
            voice_id = self.voice_options[selected_voice_name]
            self.tts_engine.setProperty('voice', voice_id)
            
            # Actualizar información de la voz
            self.update_voice_info()
            
            # Guardar preferencia
            self.save_voice_preference(selected_voice_name)
    
    def update_voice_info(self):
        """Actualizar información de la voz actual"""
        try:
            current_voice = self.tts_engine.getProperty('voice')
            # Buscar información de la voz actual
            for voice in self.available_voices:
                if voice.id == current_voice:
                    # Mostrar información adicional si está disponible
                    age_info = getattr(voice, 'age', '')
                    lang_info = getattr(voice, 'languages', [])
                    
                    info_parts = []
                    if age_info:
                        info_parts.append(f"Edad: {age_info}")
                    if lang_info and len(lang_info) > 0:
                        info_parts.append(f"Idioma: {lang_info[0] if lang_info[0] else 'N/A'}")
                    
                    info_text = " | ".join(info_parts) if info_parts else "Voz del sistema"
                    self.voice_info_var.set(info_text)
                    break
        except Exception as e:
            self.voice_info_var.set("Información no disponible")
    
    def test_voice(self):
        """Probar la voz seleccionada"""
        if self.is_speaking:
            self.stop_speaking()
            return
            
        test_messages = [
            "Hola, soy tu asistente de traducción.",
            "Esta es una prueba de voz en español.",
            "¿Te gusta cómo sueno?",
            "Puedes cambiar mi velocidad y elegir otra voz.",
            "¡Estoy aquí para ayudarte a estudiar!"
        ]
        
        # Elegir mensaje aleatorio
        import random
        test_text = random.choice(test_messages)
        
        self.speak_text(test_text)
    
    def refresh_voices(self):
        """Actualizar lista de voces disponibles"""
        try:
            # Reinicializar el motor TTS
            self.tts_engine.stop()
            self.tts_engine = pyttsx3.init()
            
            # Recargar voces
            self.available_voices = self.tts_engine.getProperty('voices')
            self.voice_options = {}
            
            # Recrear diccionario de voces
            for voice in self.available_voices:
                voice_name = voice.name
                voice_id = voice.id
                
                # Determinar información de la voz
                lang_info = ""
                gender_info = ""
                
                if 'spanish' in voice_name.lower() or 'es' in voice_id.lower():
                    lang_info = " 🇪🇸"
                elif 'english' in voice_name.lower() or 'en' in voice_id.lower():
                    lang_info = " 🇺🇸"
                elif 'french' in voice_name.lower() or 'fr' in voice_id.lower():
                    lang_info = " 🇫🇷"
                elif 'german' in voice_name.lower() or 'de' in voice_id.lower():
                    lang_info = " 🇩🇪"
                elif 'italian' in voice_name.lower() or 'it' in voice_id.lower():
                    lang_info = " 🇮🇹"
                
                if any(keyword in voice_name.lower() for keyword in ['female', 'woman', 'zira', 'helena', 'sabina', 'lucia']):
                    gender_info = " ♀"
                elif any(keyword in voice_name.lower() for keyword in ['male', 'man', 'david', 'diego', 'pablo']):
                    gender_info = " ♂"
                
                friendly_name = f"{voice_name}{lang_info}{gender_info}"
                self.voice_options[friendly_name] = voice_id
            
            # Actualizar combobox
            self.voice_combo['values'] = list(self.voice_options.keys())
            
            # Mantener selección actual si existe
            current_selection = self.selected_voice.get()
            if current_selection not in self.voice_options:
                if self.voice_options:
                    # Preferir voz en español
                    spanish_voices = [name for name in self.voice_options.keys() if '🇪🇸' in name]
                    if spanish_voices:
                        self.selected_voice.set(spanish_voices[0])
                    else:
                        self.selected_voice.set(list(self.voice_options.keys())[0])
                    self.on_voice_changed()
            
            self.status_var.set(f"✅ {len(self.available_voices)} voces encontradas")
            
        except Exception as e:
            messagebox.showerror("Error", f"Error al actualizar voces: {e}")
    
    def save_voice_preference(self, voice_name):
        """Guardar preferencia de voz"""
        try:
            preferences_file = os.path.join(self.data_dir, "preferences.json")
            
            try:
                with open(preferences_file, 'r', encoding='utf-8') as f:
                    preferences = json.load(f)
            except FileNotFoundError:
                preferences = {}
            
            preferences['selected_voice'] = voice_name
            preferences['reading_speed'] = self.reading_speed.get()
            preferences['pause_multiplier'] = self.pause_multiplier.get()
            
            with open(preferences_file, 'w', encoding='utf-8') as f:
                json.dump(preferences, f, ensure_ascii=False, indent=2)
                
        except Exception as e:
            print(f"Error guardando preferencias: {e}")
    
    def load_voice_preference(self):
        """Cargar preferencia de voz guardada"""
        try:
            preferences_file = os.path.join(self.data_dir, "preferences.json")
            
            with open(preferences_file, 'r', encoding='utf-8') as f:
                preferences = json.load(f)
            
            # Cargar voz preferida
            preferred_voice = preferences.get('selected_voice')
            if preferred_voice and preferred_voice in self.voice_options:
                self.selected_voice.set(preferred_voice)
                self.on_voice_changed()
            
            # Cargar velocidad preferida
            preferred_speed = preferences.get('reading_speed', 160)
            self.reading_speed.set(preferred_speed)
            self.tts_engine.setProperty('rate', preferred_speed)
            
            # Cargar multiplicador de pausas preferido
            preferred_pause = preferences.get('pause_multiplier', 1.0)
            self.pause_multiplier.set(preferred_pause)
            
        except FileNotFoundError:
            # Archivo no existe, usar valores por defecto
            pass
        except Exception as e:
            print(f"Error cargando preferencias: {e}")
    
    def get_voice_details(self):
        """Obtener detalles de todas las voces disponibles"""
        voice_details = []
        
        for voice in self.available_voices:
            details = {
                'name': voice.name,
                'id': voice.id,
                'age': getattr(voice, 'age', 'Desconocida'),
                'gender': getattr(voice, 'gender', 'Desconocido'),
                'languages': getattr(voice, 'languages', [])
            }
            voice_details.append(details)
        
        return voice_details
    
    def show_voice_details(self):
        """Mostrar ventana con detalles de todas las voces"""
        details_window = tk.Toplevel(self.root)
        details_window.title("🎤 Detalles de Voces")
        details_window.geometry("600x400")
        details_window.attributes('-topmost', True)
        
        frame = ttk.Frame(details_window, padding="10")
        frame.pack(fill=tk.BOTH, expand=True)
        
        # Crear treeview para mostrar voces
        columns = ('Nombre', 'Idioma', 'Género', 'Edad')
        tree = ttk.Treeview(frame, columns=columns, show='headings', height=15)
        
        for col in columns:
            tree.heading(col, text=col)
            tree.column(col, width=140)
        
        # Scrollbars
        v_scrollbar = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
        h_scrollbar = ttk.Scrollbar(frame, orient=tk.HORIZONTAL, command=tree.xview)
        tree.configure(yscrollcommand=v_scrollbar.set, xscrollcommand=h_scrollbar.set)
        
        # Llenar con datos de las voces
        voice_details = self.get_voice_details()
        for voice in voice_details:
            languages = ', '.join(voice['languages']) if voice['languages'] else 'N/A'
            tree.insert('', tk.END, values=(
                voice['name'],
                languages,
                voice['gender'],
                voice['age']
            ))
        
        # Layout
        tree.grid(row=0, column=0, sticky=(tk.W, tk.E, tk.N, tk.S))
        v_scrollbar.grid(row=0, column=1, sticky=(tk.N, tk.S))
        h_scrollbar.grid(row=1, column=0, sticky=(tk.W, tk.E))
        
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        
        # Botón para probar voz seleccionada
        def test_selected_voice():
            selection = tree.selection()
            if selection:
                item = tree.item(selection[0])
                voice_name = item['values'][0]
                
                # Encontrar el ID de la voz
                for voice in self.available_voices:
                    if voice.name == voice_name:
                        # Cambiar temporalmente la voz
                        original_voice = self.tts_engine.getProperty('voice')
                        self.tts_engine.setProperty('voice', voice.id)
                        
                        # Probar voz
                        test_text = f"Hola, soy {voice_name}. Esta es una prueba de mi voz."
                        threading.Thread(target=lambda: self.tts_engine.say(test_text) or self.tts_engine.runAndWait(), daemon=True).start()
                        
                        # Restaurar voz original después de un momento
                        def restore_voice():
                            time.sleep(3)
                            self.tts_engine.setProperty('voice', original_voice)
                        threading.Thread(target=restore_voice, daemon=True).start()
                        break
        
        ttk.Button(frame, text="🔊 Probar Voz Seleccionada", 
                  command=test_selected_voice).grid(row=2, column=0, pady=10)
    
    def update_speed_label(self, value):
        """Actualizar etiqueta de velocidad"""
        speed = int(float(value))
        self.speed_label.config(text=f"{speed} WPM")
        self.tts_engine.setProperty('rate', speed)
        
        # Guardar preferencia automáticamente
        self.save_voice_preference(self.selected_voice.get())
    
    def translate_and_read_clipboard(self):
        """FUNCIÓN PRINCIPAL: Traducir contenido del portapapeles automáticamente"""
        if self.is_speaking:
            self.stop_speaking()
            return
            
        self.main_translate_button.config(text="🔄 Procesando...", state='disabled')
        self.status_var.set("🔍 Analizando portapapeles...")
        
        threading.Thread(target=self._process_clipboard_content, daemon=True).start()
    
    def _process_clipboard_content(self):
        """Procesar contenido del portapapeles (texto o imagen)"""
        try:
            # Intentar obtener imagen del portapapeles primero
            try:
                clipboard_image = ImageGrab.grabclipboard()
                if clipboard_image:
                    self.root.after(0, lambda: self.content_type_var.set("📷 Imagen detectada - Extrayendo texto..."))
                    text = self._extract_text_from_image(clipboard_image)
                    if text and text.strip():
                        self.root.after(0, lambda: self._process_extracted_text(text, "imagen"))
                        return
                    else:
                        self.root.after(0, lambda: self.status_var.set("❌ No se pudo extraer texto de la imagen"))
                        self.root.after(0, self._reset_main_button)
                        return
            except:
                pass  # No hay imagen en portapapeles
            
            # Intentar obtener texto del portapapeles
            try:
                clipboard_text = self.root.clipboard_get()
                if clipboard_text and clipboard_text.strip():
                    self.root.after(0, lambda: self.content_type_var.set("📝 Texto detectado"))
                    self.root.after(0, lambda: self._process_extracted_text(clipboard_text.strip(), "texto"))
                    return
            except:
                pass  # No hay texto en portapapeles
            
            # No se encontró contenido válido
            self.root.after(0, lambda: self.status_var.set("❌ No hay texto ni imagen en el portapapeles"))
            self.root.after(0, lambda: messagebox.showwarning("Sin contenido", 
                "Copia texto o imagen al portapapeles antes de traducir"))
            self.root.after(0, self._reset_main_button)
            
        except Exception as e:
            self.root.after(0, lambda: self.status_var.set(f"❌ Error: {str(e)}"))
            self.root.after(0, self._reset_main_button)
    
    def _extract_text_from_image(self, image):
        """Extraer texto de imagen usando OCR"""
        try:
            # Detectar idioma automáticamente o usar el seleccionado
            lang_code = self.source_lang.get()
            if lang_code == 'auto':
                # Usar múltiples idiomas para mejor detección
                tesseract_lang = 'eng+rus+deu+jpn+chi_sim'
            else:
                lang_map = {
                    'en': 'eng',
                    'ru': 'rus',
                    'de': 'deu', 
                    'ja': 'jpn',
                    'zh': 'chi_sim'
                }
                tesseract_lang = lang_map.get(lang_code, 'eng')
            
            # Extraer texto
            text = pytesseract.image_to_string(image, lang=tesseract_lang)
            return text.strip()
            
        except Exception as e:
            print(f"Error en OCR: {e}")
            return ""
    
    def _process_extracted_text(self, text, source_type):
        """Procesar texto extraído y traducir"""
        # Mostrar texto original
        self.original_text.delete(1.0, tk.END)
        self.original_text.insert(1.0, text)
        
        # Detectar idioma si está en modo automático
        detected_lang = self._detect_language(text)
        
        if detected_lang:
            display_lang = self.languages.get(detected_lang, detected_lang)
            self.content_type_var.set(f"📝 {source_type.capitalize()} - Idioma: {display_lang}")
        
        # Traducir
        self.status_var.set("🌍 Traduciendo...")
        
        try:
            source_lang = detected_lang if detected_lang else self.source_lang.get()
            if source_lang == 'auto':
                source_lang = 'en'  # Fallback
            
            if self.online_mode.get():
                translation = self.translate_online(text, source_lang)
                self.save_to_dictionary(text, translation, source_lang)
                self.save_translation_to_history(text, translation, source_lang)
            else:
                translation = self.translate_offline(text, source_lang)
            
            # Mostrar traducción
            self.translation_text.delete(1.0, tk.END)
            self.translation_text.insert(1.0, translation)
            
            self.status_var.set("✅ Traducción completada")
            
            # Leer en voz alta automáticamente
            if self.auto_speak.get() and translation:
                self.speak_text(translation)
            
        except Exception as e:
            self.status_var.set(f"❌ Error en traducción: {str(e)}")
        
        finally:
            self._reset_main_button()
    
    def _detect_language(self, text):
        """Detectar idioma del texto de forma simple"""
        if self.source_lang.get() != 'auto':
            return self.source_lang.get()
        
        # Patrones simples para detectar idiomas
        if re.search(r'[а-яё]', text.lower()):
            return 'ru'  # Ruso
        elif re.search(r'[äöüß]', text.lower()):
            return 'de'  # Alemán
        elif re.search(r'[ひらがなカタカナ]', text):
            return 'ja'  # Japonés
        elif re.search(r'[\u4e00-\u9fff]', text):
            return 'zh'  # Chino
        elif re.search(r'[a-zA-Z]', text):
            return 'en'  # Inglés (por defecto para texto latino)
        
        return 'en'  # Fallback a inglés
    
    def _reset_main_button(self):
        """Resetear botón principal"""
        self.main_translate_button.config(
            text="🔄 TRADUCIR Y LEER 🔊",
            state='normal'
        )
    
    def translate_online(self, text, source_lang):
        """Traducir usando APIs online"""
        if len(text) > 500:
            return self.translate_long_text(text, source_lang)
        
        # Probar MyMemory primero
        translation = self.call_mymemory_api(text, source_lang)
        if translation and "NO RESULT" not in translation.upper():
            return translation
        
        # Probar LibreTranslate como backup
        translation = self.call_libretranslate_api(text, source_lang)
        if translation:
            return translation
            
        # Fallback a offline
        return self.translate_offline(text, source_lang)
    
    def call_mymemory_api(self, text, source_lang):
        """Llamar a MyMemory API"""
        try:
            url = "https://api.mymemory.translated.net/get"
            params = {
                'q': text[:500],
                'langpair': f'{source_lang}|es',
                'de': 'estudiante@traductor.app'
            }
            
            response = requests.get(url, params=params, timeout=15)
            result = response.json()
            
            if result.get('responseStatus') == 200:
                return result['responseData']['translatedText']
            return None
            
        except Exception as e:
            print(f"Error MyMemory: {e}")
            return None
    
    def call_libretranslate_api(self, text, source_lang):
        """Llamar a LibreTranslate como backup"""
        try:
            url = "https://libretranslate.de/translate"
            data = {
                'q': text[:1000],
                'source': source_lang,
                'target': 'es'
            }
            
            response = requests.post(url, json=data, timeout=20)
            if response.status_code == 200:
                return response.json().get('translatedText', '')
            return None
            
        except Exception as e:
            print(f"Error LibreTranslate: {e}")
            return None
    
    def translate_long_text(self, text, source_lang):
        """Traducir textos largos dividiéndolos"""
        sentences = re.split(r'[.!?]+', text)
        translated_sentences = []
        
        current_chunk = ""
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
                
            if len(current_chunk + sentence) > 450:
                if current_chunk:
                    translation = self.call_mymemory_api(current_chunk, source_lang)
                    if translation:
                        translated_sentences.append(translation)
                    time.sleep(0.5)
                current_chunk = sentence
            else:
                current_chunk += (". " if current_chunk else "") + sentence
        
        if current_chunk:
            translation = self.call_mymemory_api(current_chunk, source_lang)
            if translation:
                translated_sentences.append(translation)
        
        return " ".join(translated_sentences) if translated_sentences else self.translate_offline(text, source_lang)
    
    def translate_offline(self, text, source_lang):
        """Traducir usando diccionario offline"""
        dictionary = self.dictionaries.get(source_lang, {})
        
        if text in dictionary:
            return dictionary[text]
        
        # Traducir por palabras
        words = re.findall(r'\b\w+\b', text.lower())
        translated_words = []
        
        for word in words:
            translated_words.append(dictionary.get(word, f"[{word}]"))
        
        return " ".join(translated_words) if translated_words else "Traducción no disponible offline"
    
    def save_to_dictionary(self, original, translation, lang_code):
        """Guardar en diccionario offline"""
        self.dictionaries[lang_code][original] = translation
        
        dict_file = os.path.join(self.data_dir, f"dict_{lang_code}_es.json")
        with open(dict_file, 'w', encoding='utf-8') as f:
            json.dump(self.dictionaries[lang_code], f, ensure_ascii=False, indent=2)
    
    def save_translation_to_history(self, original, translation, lang_code):
        """Guardar en historial"""
        history_file = os.path.join(self.data_dir, "history.json")
        
        try:
            with open(history_file, 'r', encoding='utf-8') as f:
                history = json.load(f)
        except FileNotFoundError:
            history = []
        
        entry = {
            'timestamp': datetime.now().isoformat(),
            'source_lang': lang_code,
            'original': original,
            'translation': translation,
            'method': 'online' if self.online_mode.get() else 'offline'
        }
        
        history.append(entry)
        if len(history) > 1000:
            history = history[-1000:]
        
        with open(history_file, 'w', encoding='utf-8') as f:
            json.dump(history, f, ensure_ascii=False, indent=2)
    
    def speak_text(self, text):
        """Leer texto en voz alta"""
        if self.is_speaking:
            self.stop_speaking()
            return
        
        threading.Thread(target=self._speak_worker, args=(text,), daemon=True).start()
    
    def _speak_worker(self, text):
        """Worker para TTS con pausas naturales en puntos"""
        try:
            self.is_speaking = True
            self.should_stop_speaking = False
            
            # Actualizar velocidad
            self.tts_engine.setProperty('rate', self.reading_speed.get())
            
            # Procesar texto para manejo inteligente de pausas
            processed_text = self._process_text_for_speech(text)
            
            # Si el texto es corto, leerlo directamente
            if len(processed_text) < 100 and '.' not in processed_text[-50:]:
                if not self.should_stop_speaking:
                    self.tts_engine.say(processed_text)
                    self.tts_engine.runAndWait()
            else:
                # Para textos largos o con puntos, usar lectura segmentada
                self._read_text_with_natural_pauses(processed_text)
                    
        except Exception as e:
            print(f"Error TTS: {e}")
        finally:
            self.is_speaking = False
            self.should_stop_speaking = False
    
    def _process_text_for_speech(self, text):
        """Procesar texto para mejorar la síntesis de voz"""
        # Limpiar texto
        text = text.strip()
        
        # Reemplazar abreviaciones comunes para mejor pronunciación
        replacements = {
            'Dr.': 'Doctor',
            'Mr.': 'Mister',
            'Mrs.': 'Missis',
            'Ms.': 'Miss',
            'Prof.': 'Profesor',
            'etc.': 'etcétera',
            'vs.': 'versus',
            'ej.': 'ejemplo',
            'p.ej.': 'por ejemplo',
            'i.e.': 'es decir',
            'e.g.': 'por ejemplo',
        }
        
        for abbrev, full in replacements.items():
            text = text.replace(abbrev, full)
        
        # Normalizar espacios múltiples
        text = re.sub(r'\s+', ' ', text)
        
        return text
    
    def _read_text_with_natural_pauses(self, text):
        """Leer texto con pausas naturales en puntos"""
        try:
            # Dividir el texto en segmentos por puntos, pero mantener contexto
            segments = self._split_text_intelligently(text)
            
            for i, segment in enumerate(segments):
                if self.should_stop_speaking:
                    break
                
                segment = segment.strip()
                if not segment:
                    continue
                
                # Leer el segmento
                self.tts_engine.say(segment)
                self.tts_engine.runAndWait()
                
                # Determinar tipo de pausa según el contexto
                pause_duration = self._get_pause_duration(segment, i, len(segments))
                
                # Hacer pausa natural si no es el último segmento
                if i < len(segments) - 1 and not self.should_stop_speaking:
                    time.sleep(pause_duration)
                    
        except Exception as e:
            print(f"Error en lectura segmentada: {e}")
    
    def _split_text_intelligently(self, text):
        """Dividir texto inteligentemente para lectura natural"""
        # Patrones para diferentes tipos de puntos
        sentence_endings = r'([.!?])\s+'
        
        # Dividir por oraciones pero mantener el contexto
        parts = re.split(sentence_endings, text)
        
        segments = []
        current_segment = ""
        
        for i in range(0, len(parts), 2):
            sentence = parts[i].strip() if i < len(parts) else ""
            punctuation = parts[i + 1].strip() if i + 1 < len(parts) else ""
            
            if sentence:
                full_sentence = sentence + punctuation
                
                # Si agregar esta oración hace el segmento demasiado largo, empezar uno nuevo
                if len(current_segment + " " + full_sentence) > 200 and current_segment:
                    segments.append(current_segment.strip())
                    current_segment = full_sentence
                else:
                    current_segment += (" " if current_segment else "") + full_sentence
        
        # Agregar último segmento
        if current_segment.strip():
            segments.append(current_segment.strip())
        
        # Si no se pudo dividir inteligentemente, usar división simple
        if not segments:
            segments = [text]
        
        return segments
    
    def update_pause_label(self, value):
        """Actualizar etiqueta de multiplicador de pausas"""
        multiplier = round(float(value), 1)
        self.pause_label.config(text=f"{multiplier}x")
        
        # Guardar preferencia
        self.save_voice_preference(self.selected_voice.get())
    
    def _get_pause_duration(self, segment, index, total_segments):
        """Determinar duración de pausa según el contexto con multiplicador"""
        # Pausa base
        base_pause = 0.8
        
        # Aplicar multiplicador de usuario
        multiplier = self.pause_multiplier.get()
        
        # Analizar final del segmento
        if segment.endswith('.'):
            # Punto seguido - pausa corta
            if not segment.endswith('...'):
                return base_pause * multiplier
            else:
                # Puntos suspensivos - pausa más larga
                return base_pause * 1.5 * multiplier
                
        elif segment.endswith('!'):
            # Exclamación - pausa media
            return base_pause * 1.2 * multiplier
            
        elif segment.endswith('?'):
            # Pregunta - pausa media
            return base_pause * 1.2 * multiplier
            
        elif segment.endswith(':'):
            # Dos puntos - pausa corta
            return base_pause * 0.7 * multiplier
            
        elif segment.endswith(';'):
            # Punto y coma - pausa muy corta
            return base_pause * 0.5 * multiplier
            
        elif segment.endswith(','):
            # Coma - pausa muy corta
            return base_pause * 0.3 * multiplier
        
        # Pausa por defecto
        return base_pause * multiplier
    
    def stop_speaking(self):
        """Detener síntesis de voz"""
        self.should_stop_speaking = True
        try:
            self.tts_engine.stop()
        except:
            pass
        self.is_speaking = False
    
    def translate_document(self):
        """Traducir documento completo"""
        if self.doc_translation_active:
            messagebox.showwarning("Advertencia", "Ya hay traducción en curso")
            return
        
        file_path = filedialog.askopenfilename(
            title="Seleccionar documento",
            filetypes=[("Archivos de texto", "*.txt"), ("PDF", "*.pdf"), ("Word", "*.docx")]
        )
        
        if file_path:
            self.status_var.set("📖 Cargando documento...")
            threading.Thread(target=self._process_document, args=(file_path,), daemon=True).start()
    
    def _process_document(self, file_path):
        """Procesar y traducir documento"""
        try:
            content = self._load_document(file_path)
            if not content:
                self.root.after(0, lambda: messagebox.showerror("Error", "No se pudo leer el documento"))
                return
            
            paragraphs = self._split_paragraphs(content)
            if not paragraphs:
                self.root.after(0, lambda: messagebox.showwarning("Advertencia", "No se encontraron párrafos"))
                return
            
            self.doc_paragraphs = paragraphs
            self.doc_translations = [""] * len(paragraphs)
            self.doc_total_paragraphs = len(paragraphs)
            self.doc_current_paragraph = 0
            
            # Mostrar interfaz de documento
            self.root.after(0, self._show_document_interface)
            
            # Comenzar traducción
            self._translate_document_paragraphs()
            
        except Exception as e:
            self.root.after(0, lambda: messagebox.showerror("Error", f"Error procesando documento: {e}"))
    
    def _load_document(self, file_path):
        """Cargar contenido del documento"""
        ext = os.path.splitext(file_path)[1].lower()
        
        if ext == '.txt':
            with open(file_path, 'r', encoding='utf-8') as f:
                return f.read()
        elif ext == '.pdf':
            try:
                from PyPDF2 import PdfReader
                reader = PdfReader(file_path)
                return '\n'.join([page.extract_text() for page in reader.pages])
            except:
                return ""
        elif ext == '.docx':
            try:
                import docx
                doc = docx.Document(file_path)
                return '\n'.join([p.text for p in doc.paragraphs])
            except:
                return ""
        return ""
    
    def _split_paragraphs(self, content):
        """Dividir contenido en párrafos"""
        paragraphs = re.split(r'\n\s*\n', content.strip())
        processed = []
        
        for p in paragraphs:
            p = p.strip()
            if len(p) > 400:
                # Dividir párrafos largos
                sentences = re.split(r'[.!?]+', p)
                current = ""
                for s in sentences:
                    s = s.strip()
                    if len(current + s) > 400:
                        if current:
                            processed.append(current.strip())
                        current = s
                    else:
                        current += (". " if current else "") + s
                if current:
                    processed.append(current.strip())
            elif p:
                processed.append(p)
        
        return processed
    
    def _show_document_interface(self):
        """Mostrar interfaz de documento"""
        self.doc_translation_active = True
        self.doc_frame.grid(row=9, column=0, columnspan=2, sticky=(tk.W, tk.E), pady=(10,10))
        
        self.pause_button.config(state='normal')
        self.stop_button.config(state='normal')
        
        self.doc_progress.config(maximum=self.doc_total_paragraphs, value=0)
    
    def _translate_document_paragraphs(self):
        """Traducir párrafos del documento"""
        source_lang = self._detect_language(self.doc_paragraphs[0]) if self.doc_paragraphs else 'en'
        
        for i in range(self.doc_total_paragraphs):
            if not self.doc_translation_active:
                break
                
            while self.doc_translation_paused:
                time.sleep(0.5)
                if not self.doc_translation_active:
                    break
            
            if not self.doc_translation_active:
                break
            
            paragraph = self.doc_paragraphs[i]
            self.doc_current_paragraph = i
            
            # Actualizar UI
            self.root.after(0, lambda p=paragraph, idx=i: self._update_document_progress(p, idx))
            
            # Traducir
            try:
                if self.online_mode.get():
                    translation = self.translate_online(paragraph, source_lang)
                else:
                    translation = self.translate_offline(paragraph, source_lang)
                
                self.doc_translations[i] = translation
                
                # Actualizar traducción en UI
                self.root.after(0, lambda t=translation: self._show_paragraph_translation(t))
                
                # Leer si está habilitado
                if self.auto_speak.get():
                    self.speak_text(translation)
                    # Esperar a que termine de leer
                    while self.is_speaking and self.doc_translation_active:
                        time.sleep(0.1)
                
                time.sleep(1)  # Pausa entre párrafos
                
            except Exception as e:
                self.doc_translations[i] = f"[Error: {e}]"
        
        # Finalizar
        if self.doc_translation_active:
            self.root.after(0, self._finish_document_translation)
    
    def _update_document_progress(self, paragraph, index):
        """Actualizar progreso del documento"""
        self.original_text.delete(1.0, tk.END)
        self.original_text.insert(1.0, paragraph)
        
        self.doc_progress.config(value=index + 1)
        self.status_var.set(f"📖 Párrafo {index + 1}/{self.doc_total_paragraphs}")
    
    def _show_paragraph_translation(self, translation):
        """Mostrar traducción del párrafo actual"""
        self.translation_text.delete(1.0, tk.END)
        self.translation_text.insert(1.0, translation)
    
    def _finish_document_translation(self):
        """Finalizar traducción del documento"""
        self._save_translated_document()
        
        translated_count = sum(1 for t in self.doc_translations if t and not t.startswith("[Error"))
        
        messagebox.showinfo("Completado", 
            f"✅ Documento traducido!\n"
            f"Párrafos: {translated_count}/{self.doc_total_paragraphs}\n"
            f"Guardado en: translator_data/")
        
        self._hide_document_interface()
    
    def _save_translated_document(self):
        """Guardar documento traducido"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"documento_traducido_{timestamp}.txt"
        filepath = os.path.join(self.data_dir, filename)
        
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write("DOCUMENTO TRADUCIDO\n")
            f.write(f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            f.write(f"Párrafos: {len(self.doc_paragraphs)}\n")
            f.write("="*50 + "\n\n")
            
            for i, (original, translation) in enumerate(zip(self.doc_paragraphs, self.doc_translations)):
                f.write(f"PÁRRAFO {i+1}\n")
                f.write(f"Original: {original}\n")
                f.write(f"Traducción: {translation}\n")
                f.write("-" * 30 + "\n\n")
    
    def pause_document(self):
        """Pausar/reanudar documento"""
        self.doc_translation_paused = not self.doc_translation_paused
        
        if self.doc_translation_paused:
            self.pause_button.config(text="▶️ Reanudar")
            self.stop_speaking()
        else:
            self.pause_button.config(text="⏸️ Pausar")
    
    def stop_document(self):
        """Detener traducción de documento"""
        if messagebox.askyesno("Confirmar", "¿Detener traducción del documento?"):
            self.doc_translation_active = False
            self.stop_speaking()
            
            if any(self.doc_translations):
                self._save_translated_document()
            
            self._hide_document_interface()
    
    def _hide_document_interface(self):
        """Ocultar interfaz de documento"""
        self.doc_translation_active = False
        self.doc_translation_paused = False
        self.doc_frame.grid_remove()
        
        self.pause_button.config(state='disabled', text="⏸️ Pausar")
        self.stop_button.config(state='disabled')
        
        self.status_var.set("✅ Listo para nueva traducción")
    
    def test_api_connection(self):
        """Probar conexión con APIs"""
        def test_worker():
            try:
                self.root.after(0, lambda: self.connection_status.set("🔄 Probando APIs..."))
                
                # Probar MyMemory
                test_result = self.call_mymemory_api("Hello", 'en')
                if test_result and "hola" in test_result.lower():
                    self.root.after(0, lambda: self.connection_status.set("✅ MyMemory: Conectado"))
                    return
                
                # Probar LibreTranslate
                test_result = self.call_libretranslate_api("Hello", 'en')
                if test_result and "hola" in test_result.lower():
                    self.root.after(0, lambda: self.connection_status.set("✅ LibreTranslate: Conectado"))
                else:
                    self.root.after(0, lambda: self.connection_status.set("❌ APIs offline - Solo modo local"))
                    
            except:
                self.root.after(0, lambda: self.connection_status.set("❌ Sin conexión"))
        
        threading.Thread(target=test_worker, daemon=True).start()
    
    def show_stats(self):
        """Mostrar estadísticas de uso"""
        try:
            with open(os.path.join(self.data_dir, "history.json"), 'r', encoding='utf-8') as f:
                history = json.load(f)
        except FileNotFoundError:
            history = []
        
        stats_window = tk.Toplevel(self.root)
        stats_window.title("📊 Estadísticas")
        stats_window.geometry("400x350")
        stats_window.attributes('-topmost', True)
        
        frame = ttk.Frame(stats_window, padding="15")
        frame.pack(fill=tk.BOTH, expand=True)
        
        # Estadísticas generales
        total = len(history)
        recent = sum(1 for h in history if h.get('timestamp', '') > (datetime.now() - timedelta(days=7)).isoformat())
        
        ttk.Label(frame, text="📈 Estadísticas de Uso", font=('Arial', 14, 'bold')).pack(pady=(0,15))
        ttk.Label(frame, text=f"Total traducciones: {total}").pack(anchor=tk.W, pady=2)
        ttk.Label(frame, text=f"Última semana: {recent}").pack(anchor=tk.W, pady=2)
        
        # Por idioma
        if history:
            lang_stats = {}
            method_stats = {'online': 0, 'offline': 0}
            
            for h in history:
                lang = h.get('source_lang', 'unknown')
                method = h.get('method', 'unknown')
                lang_stats[lang] = lang_stats.get(lang, 0) + 1
                method_stats[method] = method_stats.get(method, 0) + 1
            
            ttk.Label(frame, text="\n🌍 Por idioma:", font=('Arial', 11, 'bold')).pack(anchor=tk.W)
            for lang, count in sorted(lang_stats.items(), key=lambda x: x[1], reverse=True):
                lang_name = self.languages.get(lang, lang)
                ttk.Label(frame, text=f"  • {lang_name}: {count}").pack(anchor=tk.W)
            
            ttk.Label(frame, text="\n⚡ Por método:", font=('Arial', 11, 'bold')).pack(anchor=tk.W)
            ttk.Label(frame, text=f"  • Online: {method_stats['online']}").pack(anchor=tk.W)
            ttk.Label(frame, text=f"  • Offline: {method_stats['offline']}").pack(anchor=tk.W)
        
        # Tamaño diccionarios
        ttk.Label(frame, text="\n📚 Palabras aprendidas:", font=('Arial', 11, 'bold')).pack(anchor=tk.W)
        for lang_code, dictionary in self.dictionaries.items():
            if dictionary:
                lang_name = self.languages[lang_code]
                ttk.Label(frame, text=f"  • {lang_name}: {len(dictionary)}").pack(anchor=tk.W)
        
        # Botón para limpiar historial
        ttk.Button(frame, text="🗑️ Limpiar historial", 
                  command=lambda: self._clear_history(stats_window)).pack(pady=(20,0))
    
    def _clear_history(self, window):
        """Limpiar historial"""
        if messagebox.askyesno("Confirmar", "¿Limpiar todo el historial?"):
            try:
                os.remove(os.path.join(self.data_dir, "history.json"))
                messagebox.showinfo("Listo", "Historial limpiado")
                window.destroy()
            except:
                pass
    
    def show_help(self):
        """Mostrar ayuda"""
        help_window = tk.Toplevel(self.root)
        help_window.title("❓ Ayuda")
        help_window.geometry("500x400")
        help_window.attributes('-topmost', True)
        
        text_widget = tk.Text(help_window, wrap=tk.WORD, padx=15, pady=15)
        text_widget.pack(fill=tk.BOTH, expand=True)
        
        help_text = """
🎯 TRADUCTOR INTELIGENTE - GUÍA DE USO

🔥 FUNCIÓN PRINCIPAL: "TRADUCIR Y LEER"
1. Copia cualquier texto en Word, PDF, web, etc.
2. O copia una imagen con texto (captura de pantalla)
3. Presiona el botón verde "TRADUCIR Y LEER"
4. ¡Automáticamente detecta, traduce y lee!

📖 DOCUMENTO COMPLETO:
• Usa "Traducir Documento" para archivos TXT, PDF, DOCX
• Traduce párrafo por párrafo automáticamente
• Lee cada traducción en voz alta
• Guarda el documento traducido

🎤 CONTROL AVANZADO DE PAUSAS:
• Deslizador de pausas: 0.3x a 2.0x velocidad
• Pausas inteligentes según puntuación:
  - Punto (.): Pausa estándar (0.8s)
  - Exclamación (!): Pausa media (1.2s) 
  - Pregunta (?): Pausa media (1.2s)
  - Dos puntos (:): Pausa corta (0.7s)
  - Punto y coma (;): Pausa muy corta (0.5s)
  - Coma (,): Pausa mínima (0.3s)

🎵 MEJORAS EN LECTURA:
• Lectura continua sin interrupciones
• Pausas naturales en lugar de detención
• Procesamiento inteligente de abreviaciones
• Control de velocidad independiente de pausas

⚙️ CONFIGURACIÓN:
• Auto: Detecta idioma automáticamente
• Online: Usa APIs para mejor calidad
• Auto-leer: Lee traducción automáticamente
• Velocidad: Ajusta velocidad de lectura

🌍 IDIOMAS SOPORTADOS:
• Inglés, Ruso, Alemán, Japonés, Chino → Español

💡 CONSEJOS:
• El modo online alimenta diccionarios offline
• Las imágenes se procesan con OCR automático
• Usa "Detener Voz" si necesitas silenciar
• Las traducciones se guardan automáticamente

🎵 CONTROLES DE VOZ:
• Ajusta velocidad con el deslizador
• Detener Voz cancela la lectura actual
• Al pausar documentos se detiene la voz
        """
        
        text_widget.insert(1.0, help_text)
        text_widget.config(state='disabled')
    
    def create_menu(self):
        """Crear menú de la aplicación"""
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)
        
        # Menú Archivo
        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Archivo", menu=file_menu)
        file_menu.add_command(label="Traducir Documento...", command=self.translate_document)
        file_menu.add_separator()
        file_menu.add_command(label="Salir", command=self.root.quit)
        
        # Menú Ver
        view_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Ver", menu=view_menu)
        view_menu.add_command(label="Estadísticas", command=self.show_stats)
        view_menu.add_command(label="Detalles de Voces", command=self.show_voice_details)
        view_menu.add_command(label="Probar APIs", command=self.test_api_connection)
        
        # Menú Ayuda
        help_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="Ayuda", menu=help_menu)
        help_menu.add_command(label="Cómo usar", command=self.show_help)
        help_menu.add_command(label="Acerca de...", command=self.show_about)
    
    def show_about(self):
        """Mostrar información sobre la aplicación"""
        messagebox.showinfo("Acerca de", 
            "📚 Traductor Inteligente v2.0\n\n"
            "Herramienta de traducción asistida con IA\n"
            "para estudiantes y lectores.\n\n"
            "✨ Funciones:\n"
            "• Traducción automática de portapapeles\n"
            "• OCR de imágenes\n"
            "• Síntesis de voz\n"
            "• Traducción de documentos\n"
            "• Diccionarios offline adaptativos\n\n"
            "🔧 APIs: MyMemory, LibreTranslate\n"
            "🎯 Idiomas: EN, RU, DE, JA, ZH → ES")
    
    def run(self):
        """Ejecutar la aplicación"""
        # Crear menú
        self.create_menu()
        
        # Mensaje inicial
        self.status_var.set("🚀 Traductor Inteligente iniciado - ¡Copia y traduce!")
        
        # Iniciar loop principal
        try:
            self.root.mainloop()
        except KeyboardInterrupt:
            self.cleanup_and_exit()
    
    def cleanup_and_exit(self):
        """Limpiar recursos al salir"""
        self.stop_speaking()
        self.doc_translation_active = False
        self.root.quit()

if __name__ == "__main__":
    try:
        app = SmartFloatingTranslator()
        app.run()
    except Exception as e:
        print(f"Error crítico: {e}")
        messagebox.showerror("Error", f"Error al iniciar aplicación:\n{e}")
        input("Presiona Enter para salir...")
        