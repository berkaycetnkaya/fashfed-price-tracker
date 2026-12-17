"""Tek seferlik FashFed oturum kaydetme aracı (Gerçek Google Chrome ile).

Kullanım:
    .venv\\Scripts\\python.exe save_session.py

Bilgisayarınızda kurulu gerçek Google Chrome'u açar. Hesabınıza normal şekilde
giriş yapıp (gerekirse SMS doğrulamasını tamamlayıp) ürünü sepete ekledikten
sonra terminale dönüp Enter tuşuna basın. Oluşan Base64 çıktısını GitHub
Secrets'a `FASHFED_STORAGE_STATE_B64` adıyla ekleyebilirsiniz.
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from scraper_public import normalize_fashfed_url

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.json"
STATE_JSON_PATH = ROOT / "session_state.json"
STATE_B64_PATH = ROOT / "session_state.b64.txt"
PROFILE_DIR = ROOT / ".chrome-session-profile"


def main() -> None:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    product_url = normalize_fashfed_url(config["product_url"])

    print("=" * 65)
    print("FashFed Oturum Kaydedici (Google Chrome)")
    print("=" * 65)
    print("1. Açılan Google Chrome penceresinde FashFed hesabınıza giriş yapın.")
    print("2. İkinci sekmedeki UGG 39 numara ürünü sepete ekleyebilirsiniz.")
    print("3. Giriş tamamlandıktan sonra bu pencereye dönüp ENTER tuşuna basın.")
    print("=" * 65)

    PROFILE_DIR.mkdir(exist_ok=True)

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR),
            channel="chrome",
            headless=False,
            locale="tr-TR",
            viewport=None,
            args=["--start-maximized"],
        )

        page1 = context.pages[0] if context.pages else context.new_page()
        page1.goto("https://www.fashfed.com/", wait_until="domcontentloaded")

        page2 = context.new_page()
        page2.goto(product_url, wait_until="domcontentloaded")

        input("\nGiriş işlemini tamamladıktan sonra ENTER'a basın... ")

        storage_state = context.storage_state()
        context.close()

    fashfed_cookies = [
        c for c in storage_state.get("cookies", []) if "fashfed.com" in c.get("domain", "")
    ]

    raw_json = json.dumps(storage_state, ensure_ascii=False)
    STATE_JSON_PATH.write_text(raw_json, encoding="utf-8")

    b64_str = base64.b64encode(raw_json.encode("utf-8")).decode("ascii")
    STATE_B64_PATH.write_text(b64_str, encoding="utf-8")

    print(f"\n[OK] FashFed çerez sayısı: {len(fashfed_cookies)}")
    print(f"[OK] Oturum kaydedildi: {STATE_JSON_PATH.name}")
    print(f"[OK] GitHub Secret metni kaydedildi: {STATE_B64_PATH.name}")
    print(
        "\nGitHub deponuzda Settings -> Secrets and variables -> Actions -> New repository secret:\n"
        "  Name : FASHFED_STORAGE_STATE_B64\n"
        f"  Value: {STATE_B64_PATH.name} dosyasının tüm içeriğini kopyalayıp yapıştırın.\n"
        "\n(Not: Bu dosyalar .gitignore içindedir, GitHub'a yüklenmez.)"
    )


if __name__ == "__main__":
    main()
