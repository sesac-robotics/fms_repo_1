package com.amo.passenger.ui

import android.animation.ValueAnimator
import android.graphics.Canvas
import android.graphics.Color
import android.view.View
import android.view.animation.LinearInterpolator
import android.widget.LinearLayout
import androidx.core.content.ContextCompat
import com.amo.passenger.R
import com.amo.passenger.application.Booking
import com.amo.passenger.data.MapPoint
import com.amo.passenger.data.RoadMap
import com.amo.passenger.domain.Ride
import com.amo.passenger.domain.ServiceType
import com.amo.passenger.domain.VehiclePosition
import com.amo.passenger.domain.assignedPosition
import com.amo.passenger.reportDemoMarker
import java.time.Instant
import kotlin.math.roundToInt

/** Owns one ride's map. Only animate between received reports, never past the last point. */
internal class TaxiMap(
    private val widgets: AmoWidgets,
    private val map: RoadMap,
    private val ride: Ride?,
    booking: Booking? = null
) : View(widgets.context) {
    private val taxi = checkNotNull(ContextCompat.getDrawable(context, R.drawable.taxi_marker))
    private val city = checkNotNull(ContextCompat.getDrawable(context, R.drawable.city_map))
    private val pickup = ride?.pickup ?: booking?.pickup
    private val destination = ride?.destination ?: booking?.destination?.takeUnless {
        booking.service == ServiceType.RENT
    }
    private var drawing: MapDrawing? = null
    private var marker: MapPoint? = null
    private var latest: VehiclePosition? = null
    private var animation: ValueAnimator? = null
    private val expire = Runnable { clearMarker() }
    private val waiting = if (ride?.phase?.isOpen == true && ride.vehicleNo != null) {
        widgets.string(R.string.taxi_waiting)
    } else {
        null
    }

    init {
        layoutParams =
            LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, widgets.dp(262))
        background = widgets.rounded(Color.rgb(231, 239, 233), 14)
        clipToOutline = true
        contentDescription = waiting ?: widgets.string(R.string.map_description)
    }

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        drawing = MapDrawing(map, w, h, resources.displayMetrics.density, city) {
            widgets.string(it.label())
        }
    }

    /** Stop and expire even if the next poll stalls or returns the same stale sample. */
    fun update(current: Ride, online: Boolean) {
        val now = Instant.now()
        val report = current.assignedPosition(online, now) ?: return clearMarker()
        val point = map.locate(report) ?: return clearMarker()
        if (current.id != ride?.id || current.vehicleNo != ride.vehicleNo) return clearMarker()
        val prior = latest
        if (prior != null && report.reportedAt <= prior.reportedAt) return
        latest = report
        removeCallbacks(expire)
        postDelayed(expire, report.remainingMs(now))
        val from = marker
        animation?.cancel()
        if (from == null || from == point) {
            marker = point
            invalidate()
        } else {
            animation = ValueAnimator.ofFloat(0f, 1f).apply {
                duration = 750
                interpolator = LinearInterpolator()
                addUpdateListener {
                    val f = it.animatedFraction
                    marker =
                        MapPoint(from.x + (point.x - from.x) * f, from.y + (point.y - from.y) * f)
                    invalidate()
                }
                start()
            }
        }
        val nearest = map.stops.minByOrNull { (_, stop) ->
            val dx = point.x - stop.x
            val dy = point.y - stop.y
            dx * dx + dy * dy
        }?.key
        contentDescription = widgets.string(
            R.string.taxi_map,
            current.vehicleNo.orEmpty(),
            widgets.string(nearest.label())
        )
    }

    private fun clearMarker() {
        removeCallbacks(expire)
        animation?.cancel()
        latest = null
        marker = null
        contentDescription = waiting ?: widgets.string(R.string.map_description)
        invalidate()
    }

    override fun onDetachedFromWindow() {
        clearMarker()
        super.onDetachedFromWindow()
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val board = drawing ?: return
        board.draw(canvas, pickup, destination, preview = ride == null)
        val point = marker
        if (point == null) {
            if (waiting != null) board.waiting(canvas, waiting)
            return
        }
        val pixel = board.viewport.point(point)
        val x = pixel.x.roundToInt()
        val y = pixel.y.roundToInt()
        val radius = widgets.dp(16)
        taxi.setBounds(x - radius, y - radius, x + radius, y + radius)
        taxi.draw(canvas)
        if (ride != null && animation?.isRunning != true) reportDemoMarker(ride, point)
    }
}
