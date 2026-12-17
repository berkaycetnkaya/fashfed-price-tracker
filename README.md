# FashFed Fiyat & Sepet Takipçisi

**UGG Classic Ultra Mini Platform Kadın Kahverengi Bot (39 Numara)** ürününü GitHub Actions üzerinde **7/24 (her 30 dakikada bir)** ücretsiz takip eden, hem ürün sayfası fiyatını hem de oturum açılmış **sepet içi indirimli fiyatı** kontrol edip **10.000 TL ve altına** düştüğünde **Telegram + E-posta** ile bildirim gönderen Python otomasyonu.

## Özellikler
- **İki Katmanlı Kontrol:**
  1. **Ürün Sayfası (Hızlı HTTP):** Giriş yapmadan 39 numara güncel fiyatını ve stok durumunu (`InStock`) okur.
  2. **Sepet İndirimi (Playwright + Kayıtlı Oturum):** Sepetteki ekstra kampanya / üyeye özel indirimleri kontrol eder. Oturum süresi dolarsa ürün sayfası takibi kesintisiz devam eder ve size oturum yenileme uyarısı gelir.
- **Spam Koruması:** Fiyat hedef aralığa indiğinde bir kez bildirir; yalnızca fiyat en az **50 TL** daha düşerse (veya önce yükselip tekrar düşerse) yeniden bildirim atar.
- **7/24 Bulut Otomasyonu:** Bilgisayarınız kapalıyken bile GitHub Actions üzerinde her 30 dakikada bir çalışır.

---

## Kurulum Rehberi (Adım Adım)

### 1. Telegram Bot Oluşturma (2 dk)
1. Telegram'da **@BotFather** ile sohbet başlatın ve `/newbot` yazın.
2. Botunuza bir ad ve kullanıcı adı verin; size verilen **HTTP API Token**'ı kaydedin (`TELEGRAM_BOT_TOKEN`).
3. Yeni oluşturduğunuz bota girip **Başlat (Start)** butonuna basın.
4. Kendi sohbet ID'nizi öğrenmek için **@userinfobot**'a mesaj atın; dönen `Id` numarasını kaydedin (`TELEGRAM_CHAT_ID`).

### 2. Gmail Uygulama Şifresi Alma (2 dk)
1. Google Hesabınızda **2 Adımlı Doğrulama** açık olmalıdır.
2. [Google Uygulama Şifreleri](https://myaccount.google.com/apppasswords) sayfasına gidin.
3. Uygulama adına `FashFed Tracker` yazıp oluşturun ve 16 haneli şifreyi kaydedin (`SMTP_PASSWORD`).

### 3. GitHub'a Yükleme ve Secrets Ekleme (7/24 Bulut — Giriş Gerekmez!)
1. GitHub'da **Private (Özel)** yeni bir depo oluşturun (örn. `fashfed-price-tracker`).
2. Bu klasörü o depoya push edin:
   ```powershell
   git init
   git add .
   git commit -m "Initial FashFed price tracker"
   git branch -M main
   git remote add origin https://github.com/<KULLANICI_ADINIZ>/fashfed-price-tracker.git
   git push -u origin main
   ```
3. GitHub deponuzda **Settings → Secrets and variables → Actions → New repository secret** bölümüne gidip yalnızca bildirim bilgilerinizi ekleyin:

| Secret Adı | Değer |
|---|---|
| `TELEGRAM_BOT_TOKEN` | BotFather'dan alınan token |
| `TELEGRAM_CHAT_ID` | `@userinfobot` üzerinden alınan ID |
| `SMTP_USER` | Gmail adresiniz (örn. `adiniz@gmail.com`) |
| `SMTP_PASSWORD` | 16 haneli Gmail Uygulama Şifresi |
| `EMAIL_TO` | Bildirim gidecek e-posta adresi |

4. **Actions → FashFed Fiyat Kontrolü → Run workflow** butonuna tıklayın. İlk test için `test_notify` kutucuğunu işaretleyip çalıştırarak Telegram ve E-posta bağlantınızı anında doğrulayabilirsiniz!

---

## Yerel Test Komutları
```powershell
# Sadece ürün sayfasını kontrol et (bildirim atmaz, state değiştirmez)
.venv\Scripts\python.exe main.py --public-only --dry-run

# Ürün sayfası + yerel oturumla sepet kontrolü (dry-run)
.venv\Scripts\python.exe main.py --dry-run

# Telegram & E-posta test bildirimi (.env doldurduktan sonra)
.venv\Scripts\python.exe main.py --test-notify

# Birim testlerini çalıştır
.venv\Scripts\pytest.exe -v
```
