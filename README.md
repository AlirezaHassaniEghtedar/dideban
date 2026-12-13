# دیده‌بان خدمت · Dideban

پایش اطلاعیه‌های عمومی امریه و جایگزین خدمت در دانشگاه‌ها، مراکز پژوهشی و سازمان‌های غیرنظامی. داده‌های سایت و پنل مدیریت از PostgreSQL می‌آیند. وضعیت انتشار زنده و محیط‌های آزموده‌شده در [گزارش پذیرش](docs/acceptance.md) ثبت شده‌اند.

## راه‌اندازی در ویندوز

۱. Docker Desktop را با Linux containers و Compose v2 نصب و اجرا کنید. با `docker compose version` آماده‌بودن Compose را بررسی کنید. [راهنمای نصب Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)

۲. در PowerShell و در ریشهٔ پروژه، نشانی تماس واقعی و تحت نظارت خود را جایگزین مقدار نمونه کنید. اسکریپت دو رمز تصادفی می‌سازد و فایل موجود را بازنویسی نمی‌کند.

```powershell
powershell -File scripts/make_env.ps1 -Contact 'your-address@example.org'
docker compose up --build
```

برای اجرای پس‌زمینه از `run.bat` یا `docker compose up -d --build` استفاده کنید. می‌توانید به‌جای اسکریپت، `.env.example` را به `.env` کپی کنید و `POSTGRES_PASSWORD`، `DIDEBAN_ADMIN_TOKEN` و `DIDEBAN_CRAWLER_CONTACT` را خودتان تنظیم کنید.

۳. سایت در `http://localhost:8080/` و پنل در `http://localhost:8080/admin` است. نام کاربری پنل `admin` و رمز آن مقدار `DIDEBAN_ADMIN_TOKEN` است. API مدیریت همین توکن را به‌شکل Bearer می‌پذیرد. `/health/ready` آمادگی سرویس و `/api/v1/freshness` نتیجهٔ واقعی دریافت داده را نشان می‌دهد.

## ثبت و پایش منبع از پنل

در بخش «منابع»، نشانی فید یا فهرست، مسیرهای مجاز دریافت، مشخصات ناشر، نشانی شرایط و دلیل تأیید مجوز را ثبت کنید. برای نمونه، مسیر فید و مسیر مقاله‌ها می‌توانند جدا باشند. پس از بررسی شرایط ناشر و نگهداری شواهد، وضعیت بررسی را تأیید و منبع را فعال کنید. دکمهٔ «پایش اکنون» یک کار محدود به همان منبع را در صف می‌گذارد. خطاها، تلاش بعدی و وضعیت زمان‌بند در پنل دیده می‌شوند.

[کاتالوگ اولیه](sources/catalog.json) سرنخ‌های بررسی‌شده را در اولین مهاجرت وارد می‌کند. نسخهٔ فعلی پنج سرنخ غیرفعال دارد. تا زمان احراز شرایط یک منبع، سایت می‌تواند بدون آگهی منتشرشده راه‌اندازی شود. فعال‌سازی انتشار خودکار علاوه بر مجوز ناشر به شواهد معتبر و ارزیابی کیفیت استخراج نیاز دارد. [سیاست منابع](docs/source-policy.md)

## توقف، ارتقا و پشتیبان‌گیری

```powershell
docker compose ps
docker compose logs -f api worker beat
docker compose stop
docker compose up -d --build
powershell -File scripts/backup.ps1 -Path .local/dideban.dump
powershell -File scripts/restore.ps1 -Path .local/dideban.dump -Database dideban_restore_check
```

قبل از پشتیبان‌گیری پوشهٔ مقصد را بسازید. بازیابی فقط در پایگاه تازه انجام می‌شود و وضعیت پایگاه اصلی را تغییر نمی‌دهد. پیش از ارتقا پشتیبان بگیرید و نسخهٔ جدید را با `docker compose up -d --build` اجرا کنید. [راهنمای عملیات و اجرای بومی](docs/runbook.md)

Brave و Tavily در حالت پیش‌فرض خاموش هستند. برای فعال‌سازی، شرایط حساب و نگهداری نشانی‌ها را بررسی کنید و گزینه‌ها، کلید و بودجهٔ همان سرویس را در `.env` تنظیم کنید. فید و سایت‌مپ به کلید نیاز ندارند. [مستند تأمین‌کنندگان](docs/source-policy.md)
