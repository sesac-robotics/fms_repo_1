package com.amo.passenger.ui

import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import com.amo.passenger.data.MapPoint
import com.amo.passenger.data.RoadMap
import com.amo.passenger.domain.Stop

/** Fit the board without distortion, converting metres north into decreasing screen pixels. */
internal class MapViewport(map: RoadMap, width: Float, height: Float) {
    private val scale = minOf(width / map.widthM, height / map.heightM)
    private val left = (width - scale * map.widthM) / 2
    private val bottom = (height + scale * map.heightM) / 2

    fun point(metres: MapPoint) = MapPoint(left + scale * metres.x, bottom - scale * metres.y)
}

/** Draw customer stops once per frame over the same light map in both themes. */
internal class MapDrawing(
    map: RoadMap,
    private val width: Int,
    private val height: Int,
    private val dp: Float,
    private val city: Drawable,
    private val stopName: (Stop) -> String
) {
    val viewport = MapViewport(map, width.toFloat(), height.toFloat())
    private val stops = map.stops.mapValues { viewport.point(it.value) }
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
        textAlign = Paint.Align.CENTER
        textSize = 11f * dp
        typeface = Typeface.DEFAULT_BOLD
    }

    init {
        val topLeft = viewport.point(MapPoint(0f, map.heightM))
        val bottomRight = viewport.point(MapPoint(map.widthM, 0f))
        city.setBounds(
            topLeft.x.toInt(),
            topLeft.y.toInt(),
            bottomRight.x.toInt(),
            bottomRight.y.toInt()
        )
    }

    fun waiting(canvas: Canvas, label: String) {
        val center = width / 2f
        val half = paint.measureText(label) / 2 + 8 * dp
        val edge = height - 6 * dp
        paint.color = Color.rgb(57, 64, 88)
        canvas.drawRoundRect(
            center - half,
            edge - 24 * dp,
            center + half,
            edge,
            9 * dp,
            9 * dp,
            paint
        )
        paint.color = Color.WHITE
        canvas.drawText(label, center, edge - 8 * dp, paint)
    }

    fun draw(canvas: Canvas, pickup: Stop?, destination: Stop?, preview: Boolean) {
        city.draw(canvas)
        paint.style = Paint.Style.FILL
        for ((stop, p) in stops) {
            if (!preview && stop != pickup && stop != destination) continue
            val color = when (stop) {
                pickup -> Color.rgb(0, 105, 86)
                destination -> Color.rgb(164, 61, 17)
                else -> Color.rgb(68, 88, 100)
            }
            val y = p.y + if (stop == Stop.S1 || stop == Stop.S4) 28 * dp else -28 * dp
            val label = stopName(stop)
            val half = paint.measureText(label) / 2 + 6 * dp
            val margin = minOf(half + 2 * dp, width / 2f)
            val x = p.x.coerceIn(margin, width - margin)
            paint.color = Color.WHITE
            canvas.drawCircle(p.x, p.y, 5.5f * dp, paint)
            paint.color = color
            canvas.drawCircle(p.x, p.y, 4 * dp, paint)
            canvas.drawRect(p.x - dp, minOf(y, p.y), p.x + dp, maxOf(y, p.y), paint)
            canvas.drawRoundRect(
                x - half,
                y - 9 * dp,
                x + half,
                y + 9 * dp,
                6 * dp,
                6 * dp,
                paint
            )
            paint.color = Color.WHITE
            canvas.drawText(label, x, y + 4 * dp, paint)
        }
    }
}
