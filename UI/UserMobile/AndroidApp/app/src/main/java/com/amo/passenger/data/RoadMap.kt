package com.amo.passenger.data

import com.amo.passenger.domain.Stop
import com.amo.passenger.domain.VehiclePosition
import org.json.JSONArray
import org.json.JSONObject

/** A point in the shared lower-left frame, in metres. */
internal data class MapPoint(val x: Float, val y: Float)

/** The passenger drawable supplies the roads. Only the frame and customer stops are needed here. */
internal class RoadMap(json: String) {
    private val mapId: String
    private val version: String
    val widthM: Float
    val heightM: Float
    val stops: Map<Stop, MapPoint>

    init {
        val data = JSONObject(json)
        mapId = data.getString("map_id")
        version = data.getString("version")
        val board = data.getJSONObject("frame").getJSONArray("board_m").point()
        widthM = board.x
        heightM = board.y
        val places = data.getJSONArray("places")
        stops = buildMap {
            for (i in 0 until places.length()) {
                val place = places.getJSONObject(i)
                if (place.getString("kind") != "stop") continue
                val stop = Stop.parse(place.getString("id")) ?: continue
                put(stop, place.getJSONArray("point").point())
            }
        }
    }

    /** Reject incompatible reports rather than clamping them to a misleading map edge. */
    fun locate(report: VehiclePosition): MapPoint? {
        if (report.mapId != mapId) return null
        if (report.mapVersion != version) return null
        if (report.xM !in 0f..widthM || report.yM !in 0f..heightM) return null
        return MapPoint(report.xM, report.yM)
    }
}

private fun JSONArray.point() = MapPoint(getDouble(0).toFloat(), getDouble(1).toFloat())
