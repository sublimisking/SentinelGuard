# Yayin imzalama

Guncellemeler ed25519 imza + SHA256 ile dogrulanir. Genel anahtar
`src/sentinelguard/updates/update_signing.py` icindedir; gizli anahtar
repoda tutulmaz.

Imzalanan mesaj: `SentinelGuard-update-v1\n<surum etiketi>\n<installer adi>\n<sha256 hex>`

## Yayin adimlari
1. `tools\build_release.ps1` calistir: Setup.exe ve `Setup.exe.sig` uretilir
   (gizli anahtar yoksa hata verir).
2. GitHub release'ine **iki dosyayi da** yukle: `SentinelGuard-vX.Y.Z-Setup.exe`
   ve `SentinelGuard-vX.Y.Z-Setup.exe.sig`. Release etiketi `vX.Y.Z` olmali
   (imzadaki etiketle ayni). `.sig` yoksa istemci kurulumu reddeder.

## Gizli anahtar
- Yol: `%USERPROFILE%\.sentinelguard-signing\update_ed25519.key`
- Ilk uretim: `python tools\sign_release.py keygen` (mevcut anahtarin uzerine yazmaz).
- Sifreli bir yere (parola yoneticisi / sifreli USB) en az iki yedek al.
- Anahtar kaybolursa eski istemciler yeni guncellemeleri kabul etmez.
  Anahtar degisimi, eski anahtarla imzali ve yeni genel anahtari iceren
  yeni bir surumle yapilir; once bu gecis surumu yayinlanmalidir.
- Anahtar sizarsa: yeni anahtara gecis surumu hala eski (sizmis) anahtarla
  imzalanmak zorundadir. Saldirgan da o anahtarla imza atabildiginden,
  gecis tamamlanana kadar eski istemciler saldirganin imzaladigi guncellemeyi
  de kabul eder. Bu yuzden anahtar sizarsa kullanicilara elle yeniden kurulum
  (yeni genel anahtar iceren temiz Setup.exe) duyurusu yapmak gerekir.

## GitHub hesabi
- 2FA zorunlu (tercihen passkey / donanim anahtari).
- Kisisel erisim tokenlari: en kisa omurlu, yalniz gerekli depo ve izinler;
  kullanilmayanlari iptal et; token'i repoya veya betige yazma.
- Imza, hesap ele gecirilse bile saldirganin sahte guncelleme
  yayinlamasini engeller; ama gizli anahtar GitHub'da tutulmamali.

## Kabul edilen risk
Kilitli tutamacin gercek yolu dogrulanir, ancak ayni kullanici hesabinda
kod calistirabilen bir saldirgan klasor/junction ile oynayabilir; bu tehdit
modelinin disindadir ve kabul edilen risktir.
