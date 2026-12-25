# Kurulum (bir kez yapılır, kart bilgisi gerekmez)

Bilgisayardan yapman daha kolay olur.

## 1. Depoyu aç
1. github.com'da ücretsiz hesap aç.
2. Yeni bir depo (New repository) oluştur. Adı `oyun-kanali` olsun, **Public** seç.
   Public depolarda çalıştırma ücretsizdir. Depodaki videoları başkaları da görebilir.

## 2. Dosyaları yükle
1. ZIP'i bilgisayarında aç.
2. Depoda **Add file > Upload files** seç, klasörün **içindeki her şeyi** sürükle, **Commit changes** de.
3. Depoda `.github/workflows/gunluk-video.yml` göründüğünü kontrol et.
   Görünmüyorsa (Mac gizli klasörleri saklar): **Add file > Create new file** de, ad kutusuna
   `.github/workflows/gunluk-video.yml` yaz, `gunluk-video-YEDEK.txt` içeriğini yapıştır ve kaydet.

## 3. Ücretsiz Gemini anahtarını ekle
1. https://aistudio.google.com/apikey adresinde Google hesabınla anahtar oluştur. Faturalandırmayı açma.
2. Depoda **Settings > Secrets and variables > Actions > New repository secret**.
3. Name: `GEMINI_API_KEY`, Secret: kopyaladığın anahtar. Kaydet.
   Anahtarı hiçbir dosyaya yazma ve kimseyle paylaşma.

İlk video hazır senaryoyla geldiği için anahtar olmadan da üretilir. Sonrakiler için anahtar gerekir.

## 4. Başlat
**Actions > Günlük video > Run workflow**. Bittiğinde **Issues** bölümünde indirme bağlantıları çıkar.
Bundan sonra her gün 09:17'de kendisi çalışır (GitHub yoğunsa gecikebilir).

# Her video için
1. Issue'daki bağlantıdan videoyu, kapağı ve altyazıyı indir.
2. Videoyu baştan sona izle, bilgileri kaynaklardan kontrol et.
3. YouTube Studio'ya yükle; başlık, açıklama ve etiketleri Issue'dan kopyala, kapağı ve altyazıyı ekle.
4. "AI use" sorusunu YouTube'un o anki açıklamasına göre dürüstçe yanıtla.
5. Hazır yorumu paylaşıp sabitle, ilk yorumlara cevap ver.

# Kanalı büyütmek için
- Her üretilen videoyu yükleme. Haftada en iyi 3-4 tanesini seç.
- **Run workflow** ekranındaki "Kendi görüşün" kutusunu kullan. Birbirinin aynı, seri üretim görünen
  kanallar para kazanmaya kabul edilmeyebilir; seni ayıran şey kendi yorumun, sesin ve oyun görüntündür.
- YouTube Studio'da izleyicinin ilk 30 saniyede nerede ayrıldığına bak.

# Sorun çıkarsa
- `GEMINI_API_KEY eklenmemiş`: 3. adımı tekrar yap, adı harfi harfine aynı olsun.
- `HTTP 429`: Ücretsiz günlük sınır dolmuş, ertesi gün çalışır.
- `Edge sesi çalışmadı`: Sistem kendiliğinden yedek sese (Piper) geçer.
- Saat, ses veya kaynak değiştirmek: saat `gunluk-video.yml`, diğerleri `main.py` başındaki AYARLAR.
