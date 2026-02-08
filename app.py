from flask import Flask, request, jsonify, send_file
import requests
from PIL import Image
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor
import os

# [YAPIMCI: Sulav]
app = Flask(__name__)
executor = ThreadPoolExecutor(max_workers=20) # Hız için worker artırıldı
session = requests.Session()

# --- Sulav CONFIGURATION ---
API_KEY = "Sulav"                     # Senin API anahtarın
BACKGROUND_FILENAME = "outfit.png"  # Scriptin yanına bir arka plan resmi koy!
IMAGE_TIMEOUT = 10                  
CANVAS_SIZE = (800, 800)           
BACKGROUND_MODE = 'cover'           

# Sulav API & CDN
BASE_Sulav_URL = "https://free-fire-api--tsandesh756.replit.app/get_player_personal_show"
ICON_CDN_URL = "https://cdn.jsdelivr.net/gh/ShahGCreator/icon@main/PNG/{}.png"

# Taranacak Sunucular (Otomatik Algılama İçin)
SERVERS = ["ind", "eu", "us", "sg", "me", "br", "tw", "vn", "ru"]

def fetch_player_info_auto(uid: str):
    """
    UID'yi alır, tüm serverlarda dener.
    Başarılı olursa oyuncu verisini döner.
    """
    if not uid: return None
    
    for server in SERVERS:
        try:
            # Sulav API isteği
            url = f"{BASE_Sulav_URL}?uid={uid}&server={server}"
            print(f"[Sulav-SYSTEM] Deneniyor: {server.upper()} - {uid}")
            
            resp = session.get(url, timeout=5)
            if resp.status_code == 200:
                data = resp.json()
                # Veri doğrulama: Eğer basicinfo varsa oyuncu bulunmuştur
                if "basicinfo" in data:
                    print(f"[Sulav-SUCCESS] Oyuncu bulundu! Server: {server.upper()}")
                    return data
        except Exception as e:
            print(f"[Sulav-ERROR] {server} hatası: {e}")
            continue
            
    return None

def fetch_and_process_image(item_id, size=(150, 150)):
    """CDN'den resmi çeker ve hazırlar"""
    try:
        url = ICON_CDN_URL.format(item_id)
        resp = session.get(url, timeout=IMAGE_TIMEOUT)
        resp.raise_for_status()
        img = Image.open(BytesIO(resp.content)).convert("RGBA")
        if size:
            img = img.resize(size, Image.LANCZOS)
        return img
    except Exception:
        return None

@app.route('/outfit-image', methods=['GET'])
def outfit_image():
    # 1. Parametre Kontrolü
    uid = request.args.get('uid')
    key = request.args.get('key')

    if key != API_KEY:
        return jsonify({'error': 'Unauthorized Sulav Key'}), 403
    if not uid:
        return jsonify({'error': 'Missing UID'}), 400

    # 2. Oyuncu Verisini Çek (Auto-Server)
    player_data = fetch_player_info_auto(uid)
    if player_data is None:
        return jsonify({'error': 'Player not found in any region (US, IND, EU...)'}), 404

    # 3. Kıyafet ID'lerini Ayıkla (Sulav JSON Yapısına Göre)
    # Genellikle profileinfo -> clothes içindedir.
    # Yedek olarak profileinfo -> equipedskills değil, clothes listesi lazım.
    try:
        outfit_ids = player_data.get("profileinfo", {}).get("equipedskills", [])
        # Bazen clothes string listesi gelebilir, int'e çeviriyoruz
        outfit_ids = [str(x) for x in outfit_ids]
    except:
        outfit_ids = []

    # Eğer hiç kıyafet yoksa varsayılanları ekle
    if not outfit_ids:
        # Fallback (Mecburiyet) ID'leri
        outfit_ids = ["211000000", "204000000"] 

    # 4. Kategorilere Göre Eşleştirme (Prefix Logic)
    # Free Fire ID Mantığı: 
    # 211=Kafa, 204=Maske, 203=Üst, 205=Alt, 208=Ayakkabı vb.
    
    # Sıralama ve Fallback ID'leri
    required_slots = [
        {"prefix": "211", "fallback": "211000000", "name": "Head"},    # Şapka
        {"prefix": "214", "fallback": "214000000", "name": "Face"},    # Yüz Boyası
        {"prefix": "212", "fallback": "212000000", "name": "Mask"},    # Maske/Gözlük
        {"prefix": "203", "fallback": "203000000", "name": "Top"},     # Üst
        {"prefix": "204", "fallback": "204000000", "name": "Pant"},    # Alt
        {"prefix": "205", "fallback": "205000000", "name": "Shoes"},   # Ayakkabı
        {"prefix": "208", "fallback": "208000000", "name": "Set"}      # Set Kıyafet
    ]

    used_ids = set()
    final_images_map = {}

    def get_image_for_slot(slot_idx, slot_info):
        matched_id = None
        # Kullanıcının itemleri arasında bu prefix ile başlayan var mı?
        for oid in outfit_ids:
            if oid.startswith(slot_info["prefix"]) and oid not in used_ids:
                matched_id = oid
                used_ids.add(oid)
                break
        
        # Bulamazsa varsayılanı kullanma (Boş kalsın daha iyi, veya fallback açılabilir)
        if matched_id:
            return idx, fetch_and_process_image(matched_id, size=(150, 150))
        return idx, None

    # Resimleri Paralel İndir
    futures = []
    for idx, slot in enumerate(required_slots):
        futures.append(executor.submit(get_image_for_slot, idx, slot))

    # 5. Arka Planı Hazırla
    bg_path = os.path.join(os.path.dirname(__file__), BACKGROUND_FILENAME)
    try:
        if os.path.exists(bg_path):
            background_image = Image.open(bg_path).convert("RGBA")
        else:
            # Resim yoksa Siyah Arka Plan oluştur
            background_image = Image.new("RGBA", (800, 800), (20, 20, 20, 255))
    except:
        background_image = Image.new("RGBA", (800, 800), (20, 20, 20, 255))

    bg_w, bg_h = background_image.size
    
    # Canvas Ayarları
    canvas_w, canvas_h = CANVAS_SIZE
    scale = max(canvas_w / bg_w, canvas_h / bg_h)
    new_w, new_h = max(1, int(bg_w * scale)), max(1, int(bg_h * scale))
    background_resized = background_image.resize((new_w, new_h), Image.LANCZOS)
    
    offset_x = (canvas_w - new_w) // 2
    offset_y = (canvas_h - new_h) // 2

    canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 255))
    canvas.paste(background_resized, (offset_x, offset_y), background_resized)

    # 6. Koordinatlar (x, y, w, h)
    # Bu koordinatlar "outfit.png" şablonuna göre ayarlanmıştır.
    positions = [
        {'x': 325, 'y': 50, 'h': 150, 'w': 150},   # Head
        {'x': 575, 'y': 150, 'h': 150, 'w': 150},  # Face
        {'x': 100, 'y': 150, 'h': 150, 'w': 150},  # Mask
        {'x': 325, 'y': 250, 'h': 150, 'w': 150},  # Top
        {'x': 325, 'y': 420, 'h': 150, 'w': 150},  # Pant
        {'x': 325, 'y': 600, 'h': 150, 'w': 150},  # Shoes
        {'x': 575, 'y': 550, 'h': 150, 'w': 150}   # Set/Extra
    ]

    # Resimleri Yapıştır
    for future in futures:
        idx, img = future.result()
        if img and idx < len(positions):
            pos = positions[idx]
            # Basit yerleştirme
            canvas.paste(img, (pos['x'], pos['y']), img)

    # 7. Sonucu Gönder
    output = BytesIO()
    canvas.save(output, format='PNG')
    output.seek(0)
    return send_file(output, mimetype='image/png')

@app.route('/', methods=['GET'])
def home():
    return jsonify({"status": "Sulav Outfit API Online", "version": "V2.0-AutoServer"})

if __name__ == '__main__':
    print(f"{Fore.GREEN}[Sulav] OUTFIT API BAŞLATILDI...")
    # Debug False for production
    app.run(host='0.0.0.0', port=5000, debug=True)