package cl.munilaserena.sgr

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import java.io.ByteArrayOutputStream
import java.io.File

private const val MAX_EDGE = 1600
private const val TARGET_BYTES = 1_800_000

fun compressEvidenceImage(source: File, output: File): File {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeFile(source.absolutePath, bounds)
    require(bounds.outWidth > 0 && bounds.outHeight > 0) { "El archivo seleccionado no es una imagen válida." }

    var sampleSize = 1
    while (bounds.outWidth / sampleSize > MAX_EDGE || bounds.outHeight / sampleSize > MAX_EDGE) {
        sampleSize *= 2
    }
    var bitmap = BitmapFactory.decodeFile(
        source.absolutePath,
        BitmapFactory.Options().apply { inSampleSize = sampleSize; inPreferredConfig = Bitmap.Config.RGB_565 },
    ) ?: throw IllegalArgumentException("No se pudo procesar la imagen seleccionada.")

    try {
        var quality = 82
        var encoded: ByteArray
        do {
            encoded = ByteArrayOutputStream().use { buffer ->
                bitmap.compress(Bitmap.CompressFormat.JPEG, quality, buffer)
                buffer.toByteArray()
            }
            if (encoded.size <= TARGET_BYTES) break
            if (quality > 62) {
                quality -= 10
            } else {
                val width = (bitmap.width * 0.78f).toInt().coerceAtLeast(1)
                val height = (bitmap.height * 0.78f).toInt().coerceAtLeast(1)
                val smaller = Bitmap.createScaledBitmap(bitmap, width, height, true)
                if (smaller !== bitmap) bitmap.recycle()
                bitmap = smaller
                quality = 76
            }
        } while (bitmap.width > 320 && bitmap.height > 320)

        output.writeBytes(encoded)
        return output
    } finally {
        bitmap.recycle()
    }
}
