# Document → Knowledge (doc2kb)

برنامهٔ مستقلی که اسناد صنعتی و نقشههای فرآیندی را بارگذاری میکند، متن آنها را
استخراج میکند و در یک **هسته دانشی محلی BM25** ذخیره میکند تا بلافاصله قابل
جستجو / قابل صدور برای سایر هستهها باشد.

> نکته: این برنامه مستقل است، الگوی ذخیرهسازی همان «دانشنامهٔ BM25» است:
> `SQLite` برای اسناد/تکهها + یک رنکر BM25 داخلی (بدون سرویس ابری). خروجی
> JSONL را میشود وارد هر هستهٔ دیگری (مثلاً U600) کرد.

---

## ۱. اجرا

### لینوکس / مک
```bash
cd doc2kb
chmod +x run.sh install_ocr.sh
./run.sh                       # http://127.0.0.1:8000
```

### ویندوز
روی `run.bat` دوبار کلیک کنید.

### دستی
```bash
python3 -m pip install -r requirements.txt
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### فایل اجرایی ویندوز (doc2kb.exe)

خودکار: از بخش **Releases** مخزن، آخرین `doc2kb.exe` را از ریلیز
`Windows latest` دانلود کنید (ساخت خودکار توسط Actions). فایل را در هر پوشه‌ای
اجرا کنید؛ داده‌ها در پوشهٔ `data` کنار همان فایل ذخیره می‌شوند و مرورگر به‌صورت
خودکار روی `http://127.0.0.1:8000` باز می‌شود.

ساخت دستی روی ویندوز: فایل `build_exe.bat` را اجرا کنید (نیازمند Python 3.10+).
خروجی: `dist\doc2kb.exe`. توجه: این فایل بدون PaddleOCR ساخته می‌شود؛ PDFهای
اسکنی و تصاویر در نسخهٔ EXE پشتیبانی نمی‌شوند مگر آنکه RAGFlow تنظیم شده باشد.

### OCR (برای تصاویر اسکنشده و PDF اسکنی)
```bash
./install_ocr.sh               # ویندوز: install_ocr.bat
```
سپس سرویس را مجدداً راهاندازی کنید و `/api/ocr/status` را ببینید. زبان پیشفرض `fa` است؛
اگر مدل فارسی در نسخهٔ نصبشده موجود نباشد، برنامه به `en` سقوط میکند و هشدار
می دهد.

> **Linux ARM64 (مثل Raspberry Pi / Graviton / کانتینر Apple Silicon):** wheel
> پیشساختهٔ PaddlePaddle 3.x روی inference دچار SIGSEGV میشود. adapter بهطور
> خودکار از موتور `onnxruntime` استفاده میکند (`engine=onnxruntime`)؛ نصب
> `onnxruntime` هم در اسکریپت نصب OCR گنجانده شده است. وضعیت در
> `/api/ocr/status` فیلد `engine` را نشان میدهد.

تنظیمات با متغیرهای محیطی:

| متغیر | پیشفرض | توضیح |
|---|---|---|
| `DOC2KB_OCR_LANG` | `fa` | زبان PaddleOCR |
| `DOC2KB_OCR_MIN_CONF` | `0.45` | حداقل اطمینان پذیرش متن |
| `DOC2KB_PDF_DPI` | `200` | DPI رندر صفحات اسکنی |
| `DOC2KB_DATA_DIR` | `./data` | محل دیتابیس و فایلهای آپلودشده |
| `DOC2KB_CHUNK_SIZE` | `900` | اندازهٔ تکههای بازیابی |

---

## ۲. فرمتهای پشتیبانی شده

| دسته | پسوندها | روش |
|---|---|---|
| PDF | `.pdf` | متن بومی PyMuPDF؛ اگر صفحهای تقریباً خالی بود، رندر + PaddleOCR |
| Word | `.docx`, `.doc` | python-docx؛ برای `.doc` از LibreOffice/antiword استفاده میشود |
| Excel | `.xlsx`, `.xlsm`, `.xls` | pandas + openpyxl/xlrd؛ هر شیت به متن جدولی تبدیل میشود |
| تصاویر | `.png`, `.jpg`, `.tif`, `.tiff`, `.bmp`, `.webp` | PaddleOCR؛ TIFF چندصفحهای هم پشتیبانی میشود |
| متن | `.txt`, `.md`, `.csv`, `.tsv`, `.json`, `.yaml`, `.log` | خواندن با utf-8/cp1256/cp1252 |

**نقشههای P&ID / PFD:** حالت `diagram` (یا تشخیص خودکار) علاوه بر متن OCR،
سطرها را بر اساس مختصات گروهبندی میکند، تگ تجهیزات (`C-6001`) و شماره خطوط
(`1"-PL-6001-A1A`) را استخراج میکند و یک خلاصهٔ قابل جستجو به متن اضافه میکند.
روابط بصری (جهت جریان، اتصالات) بهصورت گراف ذخیره نمیشود؛ فقط متن و برچسبها
وارد هسته دانشی میشود.

---

## ۳. رابط کاربری

صفحهٔ اصلی چهار بخش دارد: بارگذاری چندفایله (Drag & Drop)، اسکن پوشهٔ محلی،
جستجوی BM25، و فهرست اسناد (نمایش متن / حذف / بازسازی ایندکس / دریافت JSONL).
همه چیز محلی است؛ هیچ سندی به بیرون ارسال نمیشود.

---

## ۴. API

| متد | مسیر | توضیح |
|---|---|---|
| GET | `/health` | وضعیت، آمار دانشنامه، وضعیت OCR |
| GET | `/api/formats` | پسوندهای پشتیبانی شده |
| GET | `/api/ocr/status` | نصب/بارگیری بودن PaddleOCR و زبان آن |
| POST | `/api/ingest` | آپلود multipart: `files` (چندتا)، `title`, `tags`, `mode` |
| POST | `/api/ingest/path` | `{path, recursive, tags, mode}` — اسکن پوشه روی همان رایانه |
| POST | `/api/search` | `{query, k}` — جستجوی BM25 روی تکهها |
| GET | `/api/documents` | فهرست اسناد (بدون متن کامل) |
| GET | `/api/documents/{id}` | متن کامل و متادیتا |
| DELETE | `/api/documents/{id}` | حذف سند و بازسازی ایندکس |
| POST | `/api/reindex` | بازسازی ایندکس |
| GET | `/api/export/jsonl` | صدور تمام اسناد به JSONL |

نمونه:

```bash
curl -F "files=@design.pdf" -F "mode=auto" -F "tags=طراحی" \
  http://127.0.0.1:8000/api/ingest

curl -H "Content-Type: application/json" \
  -d '{"query":"C-6001 دمای راکتور","k":5}' \
  http://127.0.0.1:8000/api/search

curl -X POST -H "Content-Type: application/json" \
  -d '{"path":"D:\\U600\\process document","mode":"diagram"}' \
  http://127.0.0.1:8000/api/ingest/path
```

---

## ۵. ساختار

```
doc2kb/
├── app/
│   ├── config.py        تنظیمات محیطی
│   ├── db.py            SQLite: documents + chunks
│   ├── text_utils.py    نرمالسازی، tokenize، chunking
│   ├── bm25.py          رنکر BM25 بدون وابستگی خارجی
│   ├── kb.py            نمای درحافظهٔ ایندکس + جستجو
│   ├── ocr.py          adapter پدلOCR (نسخه 2 و 3)
│   ├── diagram.py       تبدیل جعبههای OCR به متن چیدمانی + استخراج تگ
│   ├── extract.py       استخراج متن از PDF/Excel/Word/Image/Text
│   ├── ingest.py        آپلود / اسکن پوشه → KB
│   ├── main.py          FastAPI
│   └── static/index.html  رابط وب فارسی RTL
└── tests/test_all.py
```

---

## ۶. تست

```bash
python3 -m unittest discover -s tests -v
```

---

## ۷. محدودیتها

- OCR کیفیت به وضوح اسکن بستگی دارد؛ اسناد اسکنی با چرخش زیاد را اول صاف کنید.
- فایل `.doc` بدون LibreOffice/antiword خوانده نمیشود.
- تشخیص نقشه فقط متن/تگها را می گیرد؛ فلشها و اتصالات به گراف تبدیل نمیشوند.
- حداکثر حجم هر فایل و تعداد فایلهای هر درخواست قابل تنظیم است (`config.py`).
