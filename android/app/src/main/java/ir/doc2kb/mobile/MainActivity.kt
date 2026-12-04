package ir.doc2kb.mobile

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.MediaStore
import android.provider.OpenableColumns
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.core.content.FileProvider
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.util.concurrent.TimeUnit

class MainActivity : Activity() {
    private val client = OkHttpClient.Builder()
        .callTimeout(180, TimeUnit.SECONDS)
        .readTimeout(180, TimeUnit.SECONDS)
        .build()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    private lateinit var serverEdit: EditText
    private lateinit var tagsEdit: EditText
    private lateinit var modeSpinner: android.widget.Spinner
    private lateinit var queryEdit: EditText
    private lateinit var pickedText: TextView
    private lateinit var output: TextView

    private val selected = mutableListOf<Uri>()
    private var photoUri: Uri? = null
    private var pendingCamera = false

    companion object {
        private const val REQ_PICK = 2002
        private const val REQ_CAMERA = 2003
        private const val REQ_PERMISSION = 2004
        private const val PREFS = "doc2kb"
        private const val KEY_SERVER = "server"
        private const val DEFAULT_SERVER = "http://192.168.1.10:8000"
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val prefs = getSharedPreferences(PREFS, Context.MODE_PRIVATE)

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_RTL
            setPadding(dp(16), dp(16), dp(16), dp(24))
        }
        val scroll = ScrollView(this).apply { addView(root, match()) }

        addTitle(root)
        serverEdit = addEdit(root, "آدرس سرویس روی کامپیوتر", DEFAULT_SERVER)
        serverEdit.setText(prefs.getString(KEY_SERVER, DEFAULT_SERVER))
        serverEdit.textDirection = View.TEXT_DIRECTION_LTR
        addButton(root, "دریافت آدرس LAN از سرویس") { pair() }

        addLabel(root, "حالت استخراج")
        modeSpinner = android.widget.Spinner(this).apply {
            adapter = android.widget.ArrayAdapter(
                this@MainActivity,
                android.R.layout.simple_spinner_dropdown_item,
                arrayOf("خودکار (تشخیص نقشه)", "سند متنی", "نقشه فرآیند / P&ID"),
            )
        }
        root.addView(modeSpinner, match())

        tagsEdit = addEdit(root, "برچسبها (با کاما جدا کنید)", "طراحی, فرآیند")

        val actions = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutParams = LinearLayout.LayoutParams(matchParent(), wrapContent()).apply { topMargin = dp(12) }
        }
        actions.addView(button("انتخاب فایل") { pickFiles() }, weight())
        actions.addView(button("عکس بگیر") { takePhoto() }, weight())
        actions.addView(button("آپلود") { upload() }, weight())
        root.addView(actions, match())

        pickedText = addLabel(root, "هیچ فایلی انتخاب نشده است")
        addButton(root, "پاک کردن انتخاب‌ها") {
            selected.clear()
            refreshPicked()
        }
        addButton(root, "وضعیت OCR") { ocrStatus() }

        addLabel(root, "جستجو در هسته دانشی")
        queryEdit = addEdit(root, "مثلاً C-6001 دمای راکتور", "")
        queryEdit.textDirection = View.TEXT_DIRECTION_ANY_RTL
        addButton(root, "جستجوی BM25") { search() }

        output = TextView(this).apply {
            textSize = 13f
            setTextIsSelectable(true)
            setPadding(dp(10), dp(10), dp(10), dp(10))
            setBackgroundColor(0xFFE8EEF9.toInt())
            layoutParams = LinearLayout.LayoutParams(matchParent(), wrapContent()).apply { topMargin = dp(16) }
        }
        root.addView(output)
        output.text = "آدرس سرویس را تنظیم کنید، سپس فایل یا عکس انتخاب و آپلود کنید."

        setContentView(scroll)
    }

    override fun onPause() {
        super.onPause()
        getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putString(KEY_SERVER, serverEdit.text.toString().trim()).apply()
    }

    private fun dp(value: Int) = (value * resources.displayMetrics.density).toInt()
    private fun match() = LinearLayout.LayoutParams(matchParent(), wrapContent())
    private fun matchParent() = ViewGroup.LayoutParams.MATCH_PARENT
    private fun wrapContent() = ViewGroup.LayoutParams.WRAP_CONTENT
    private fun weight() = LinearLayout.LayoutParams(0, wrapContent(), 1f)

    private fun addTitle(root: LinearLayout) {
        val title = TextView(this).apply {
            text = "اسناد و نقشهها → هسته دانشی"
            textSize = 22f
            setTextColor(0xFF0F172A.toInt())
        }
        root.addView(title, match())
        val sub = TextView(this).apply {
            text = "pdf / Word / Excel / عکس اسکنشده / P&ID — پردازش روی کامپیوتر"
            textSize = 12f
            setTextColor(0xFF5B6B8C.toInt())
        }
        root.addView(sub, match())
    }

    private fun addLabel(root: LinearLayout, text: String): TextView {
        val view = TextView(this).apply {
            this.text = text
            textSize = 13f
            setTextColor(0xFF5B6B8C.toInt())
            layoutParams = LinearLayout.LayoutParams(matchParent(), wrapContent()).apply { topMargin = dp(12) }
        }
        root.addView(view, match())
        return view
    }

    private fun addEdit(root: LinearLayout, hint: String, value: String): EditText {
        val view = EditText(this).apply {
            this.hint = hint
            setText(value)
            isSingleLine = true
            textSize = 14f
            setBackgroundColor(0xFFFFFFFF.toInt())
            setPadding(dp(10), dp(10), dp(10), dp(10))
            layoutParams = LinearLayout.LayoutParams(matchParent(), wrapContent()).apply { topMargin = dp(4) }
        }
        root.addView(view, match())
        return view
    }

    private fun button(text: String, click: () -> Unit): Button = Button(this).apply {
        this.text = text
        textSize = 12f
        setOnClickListener { click() }
    }

    private fun addButton(root: LinearLayout, text: String, click: () -> Unit): Button {
        val view = button(text, click).apply {
            layoutParams = LinearLayout.LayoutParams(matchParent(), wrapContent()).apply { topMargin = dp(8) }
        }
        root.addView(view, match())
        return view
    }

    private fun baseUrl(): String = serverEdit.text.toString().trim().trimEnd('/')
        .ifEmpty { DEFAULT_SERVER }

    private fun request(path: String): Request.Builder = Request.Builder().url(baseUrl() + path)

    private fun get(path: String): String {
        client.newCall(request(path).get().build()).execute().use { response ->
            val body = response.body?.string().orEmpty()
            if (!response.isSuccessful) throw IOException("HTTP ${response.code}: $body")
            return body
        }
    }

    private fun postJson(path: String, json: JSONObject): String {
        val body = json.toString().toRequestBody("application/json; charset=utf-8".toMediaType())
        client.newCall(request(path).post(body).build()).execute().use { response ->
            val text = response.body?.string().orEmpty()
            if (!response.isSuccessful) throw IOException("HTTP ${response.code}: $text")
            return text
        }
    }

    private fun displayName(uri: Uri): String {
        var name: String? = null
        contentResolver.query(uri, null, null, null, null)?.use { cursor ->
            val index = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
            if (index >= 0 && cursor.moveToFirst()) name = cursor.getString(index)
        }
        return name ?: uri.lastPathSegment ?: "file"
    }

    private fun refreshPicked() {
        pickedText.text = if (selected.isEmpty()) {
            "هیچ فایلی انتخاب نشده است"
        } else {
            selected.joinToString("\n") { "• ${displayName(it)}" }
        }
    }

    private fun pickFiles() {
        val intent = Intent(Intent.ACTION_GET_CONTENT).apply {
            type = "*/*"
            putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
            addCategory(Intent.CATEGORY_OPENABLE)
        }
        startActivityForResult(Intent.createChooser(intent, "انتخاب اسناد"), REQ_PICK)
    }

    private fun takePhoto() {
        if (checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            pendingCamera = true
            requestPermissions(arrayOf(Manifest.permission.CAMERA), REQ_PERMISSION)
            return
        }
        val dir = File(cacheDir, "camera").apply { mkdirs() }
        val file = File(dir, "photo_${System.currentTimeMillis()}.jpg")
        photoUri = FileProvider.getUriForFile(this, "$packageName.fileprovider", file)
        val intent = Intent(MediaStore.ACTION_IMAGE_CAPTURE).apply {
            putExtra(MediaStore.EXTRA_OUTPUT, photoUri)
            addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
        }
        startActivityForResult(intent, REQ_CAMERA)
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray,
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQ_PERMISSION && pendingCamera &&
            grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED
        ) {
            pendingCamera = false
            takePhoto()
        }
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (resultCode != Activity.RESULT_OK) return
        when (requestCode) {
            REQ_PICK -> {
                data?.clipData?.let { clip ->
                    for (i in 0 until clip.itemCount) selected.add(clip.getItemAt(i).uri)
                } ?: data?.data?.let { selected.add(it) }
                refreshPicked()
            }
            REQ_CAMERA -> {
                photoUri?.let {
                    selected.add(it)
                    photoUri = null
                    refreshPicked()
                }
            }
        }
    }

    private fun upload() {
        if (selected.isEmpty()) {
            Toast.makeText(this, "اول فایلی انتخاب کن", Toast.LENGTH_SHORT).show()
            return
        }
        val files = selected.toList()
        val mode = when (modeSpinner.selectedItemPosition) {
            1 -> "document"
            2 -> "diagram"
            else -> "auto"
        }
        val tags = tagsEdit.text.toString().trim()
        output.text = "در حال آپلود ${files.size} فایل…"
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    val builder = MultipartBody.Builder().setType(MultipartBody.FORM)
                        .addFormDataPart("mode", mode)
                        .addFormDataPart("tags", tags)
                    files.forEachIndexed { index, uri ->
                        val name = displayName(uri)
                        val bytes = contentResolver.openInputStream(uri)?.use { it.readBytes() }
                            ?: throw IOException("خواندن $name ناموفق بود")
                        builder.addFormDataPart(
                            "files", name, bytes.toRequestBody("application/octet-stream".toMediaType())
                        )
                    }
                    postMultipart("/api/ingest", builder.build())
                }
            }
            output.text = result.fold(
                onSuccess = { prettyIngest(it) },
                onFailure = { "خطا: ${it.message}\nآدرس سرویس و Wi-Fi را بررسی کن." },
            )
        }
    }

    private fun postMultipart(path: String, body: okhttp3.RequestBody): String {
        client.newCall(request(path).post(body).build()).execute().use { response ->
            val text = response.body?.string().orEmpty()
            if (!response.isSuccessful) throw IOException("HTTP ${response.code}: $text")
            return text
        }
    }

    private fun prettyIngest(raw: String): String {
        val root = JSONObject(raw)
        val results = root.optJSONArray("results") ?: return raw
        val lines = mutableListOf<String>()
        for (i in 0 until results.length()) {
            val item = results.getJSONObject(i)
            val name = item.optString("filename", "file")
            val status = item.optString("status", "?")
            val doc = item.optJSONObject("document")
            val chars = doc?.optInt("char_count") ?: item.optJSONObject("meta")?.optInt("char_count") ?: 0
            lines.add("• $name → $status ($chars کاراکتر)")
            val error = item.optString("error", "")
            if (error.isNotEmpty()) lines.add("   $error")
        }
        return "نتیجهٔ آپلود:\n" + lines.joinToString("\n")
    }

    private fun search() {
        val query = queryEdit.text.toString().trim()
        if (query.isEmpty()) {
            Toast.makeText(this, "عبارتی وارد کن", Toast.LENGTH_SHORT).show()
            return
        }
        output.text = "در حال جستجو…"
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    val body = JSONObject().apply {
                        put("query", query)
                        put("k", 5)
                    }
                    postJson("/api/search", body)
                }
            }
            output.text = result.fold(
                onSuccess = { prettySearch(it) },
                onFailure = { "خطا: ${it.message}" },
            )
        }
    }

    private fun prettySearch(raw: String): String {
        val root = JSONObject(raw)
        val count = root.optInt("count", 0)
        val results = root.optJSONArray("results") ?: return "نتیجهای یافت نشد."
        val lines = mutableListOf("نتایج: $count")
        for (i in 0 until results.length()) {
            val item = results.getJSONObject(i)
            lines.add("• ${item.optString("title")} — امتیاز ${item.optString("score")}")
            lines.add("  ${item.optString("snippet")}")
        }
        return lines.joinToString("\n\n")
    }

    private fun ocrStatus() {
        output.text = "در حال بررسی OCR…"
        scope.launch {
            val result = withContext(Dispatchers.IO) { runCatching { get("/api/ocr/status") } }
            output.text = result.fold(
                onSuccess = {
                    val obj = JSONObject(it)
                    if (obj.optBoolean("available", false)) {
                        "PaddleOCR محلی آماده است.\nزبان: ${obj.optString("loaded_lang", obj.optString("language"))}"
                    } else {
                        "PaddleOCR نصب نشده است.\n${obj.optString("hint", "")}"
                    }
                },
                onFailure = { "خطا: ${it.message}" },
            )
        }
    }

    private fun pair() {
        output.text = "در حال دریافت آدرس LAN…"
        scope.launch {
            val result = withContext(Dispatchers.IO) { runCatching { get("/api/pair") } }
            output.text = result.fold(
                onSuccess = {
                    val obj = JSONObject(it)
                    val urls = obj.optJSONArray("urls")
                    val list = mutableListOf<String>()
                    if (urls != null) for (i in 0 until urls.length()) list.add(urls.getString(i))
                    if (list.isNotEmpty()) {
                        serverEdit.setText(list.first())
                        getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                            .edit().putString(KEY_SERVER, list.first()).apply()
                    }
                    "آدرسهای پیشنهادی:\n" + list.joinToString("\n") + "\n\n" + obj.optString("note", "")
                },
                onFailure = { "خطا: ${it.message}" },
            )
        }
    }
}
