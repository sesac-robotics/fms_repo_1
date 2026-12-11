package com.amo.passenger.ui

import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.LinearLayout
import com.amo.passenger.R
import com.amo.passenger.application.AmoUiState
import com.amo.passenger.application.Booking
import com.amo.passenger.domain.RideRequest
import com.amo.passenger.domain.ServiceType
import com.amo.passenger.domain.Stop

/** Select a service, then show only its required booking fields. */
internal class BookingForm(private val widgets: AmoWidgets) {
    fun render(state: AmoUiState, edit: (Booking) -> Unit, request: () -> Unit): LinearLayout =
        with(widgets) {
            val form = state.booking
            val cargo = form.service == ServiceType.CARGO
            val pickup = if (cargo) R.string.cargo_pickup else R.string.pickup
            val drop = if (cargo) R.string.cargo_drop else R.string.destination
            card().apply {
                add(
                    choices(ServiceType.entries, form.service, { string(it.label()) }) {
                        edit(form.copy(service = it))
                    }
                )
                add(text(string(pickup), 14, palette.muted, true), 14)
                add(stopButton(pickup, form.pickup) { edit(form.copy(pickup = it)) }, 6)
                if (form.service == ServiceType.RENT) {
                    add(text(string(R.string.rent_duration), 14, palette.muted, true), 12)
                    val options = RideRequest.rentalDurations
                    val minutes = { seconds: Int -> string(R.string.rent_minutes, seconds / 60) }
                    add(
                        choices(options, form.rentalDurationS, minutes) {
                            edit(form.copy(rentalDurationS = it))
                        },
                        6
                    )
                } else {
                    add(text(string(drop), 14, palette.muted, true), 12)
                    add(stopButton(drop, form.destination) { edit(form.copy(destination = it)) }, 6)
                }
                val action = when (form.service) {
                    ServiceType.ONE_WAY -> R.string.request_ride
                    ServiceType.RENT -> R.string.request_rental
                    ServiceType.CARGO -> R.string.request_cargo
                }
                add(
                    button(string(action), primary = true, action = request).apply {
                        isEnabled = !state.busy && form.request() != null
                    },
                    16
                )
            }
        }

    private fun <T> choices(
        options: List<T>,
        selected: T,
        label: (T) -> String,
        select: (T) -> Unit
    ): LinearLayout = with(widgets) {
        row().apply {
            options.forEachIndexed { index, value ->
                val option = button(label(value), value == selected) { select(value) }
                option.isSelected = value == selected
                val params = LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f)
                if (index > 0) params.marginStart = dp(5)
                addView(option, params)
            }
        }
    }

    private fun stopButton(heading: Int, selected: Stop?, choose: (Stop) -> Unit) = with(widgets) {
        val choices = Stop.entries
        button(string(selected?.label() ?: R.string.choose_stop)) {
            dialog()
                .setTitle(heading)
                .setSingleChoiceItems(
                    choices.map { string(it.label()) }.toTypedArray(),
                    selected?.ordinal ?: -1
                ) { dialog, index ->
                    choose(choices[index])
                    dialog.dismiss()
                }
                .setNegativeButton(R.string.close, null)
                .show()
        }.apply { contentDescription = "${string(heading)}. $text" }
    }
}
