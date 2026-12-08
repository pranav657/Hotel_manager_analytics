
import streamlit as st
from streamlit_autorefresh import st_autorefresh
import pandas as pd
import plotly.express as px

from datetime import date, datetime, timedelta
from io import BytesIO
import logging
import threading
import time as time_module

from db import (
    init,
    add_booking,
    get_bookings,
    remove_booking,
    add_charge,
    get_charges,
    sync_booking_statuses,
    available_rooms,
    get_room_availability,
    update_booking,
    checkout_guest,
    reset_guest_ids,
    ROOM_TYPES,
    DEFAULT_PRICES,
    BOOKING_STATUSES
)

st.set_page_config(
    page_title="Hotel Manager Dashboard",
    page_icon="🏨",
    layout="wide"
)

init()

# Refresh the dashboard every 15 seconds so automatic checkout status and room
# availability become visible without the manager manually refreshing the page.
st_autorefresh(interval=15_000, key="hotel_auto_checkout_refresh")


def _automatic_checkout_monitor():
    """Check scheduled checkout deadlines every 15 seconds while Streamlit runs."""
    while True:
        try:
            sync_booking_statuses(datetime.now().isoformat(timespec="seconds"))
        except Exception:
            logging.exception("Automatic checkout monitor encountered an error")
        time_module.sleep(15)


@st.cache_resource
def start_automatic_checkout_monitor():
    monitor = threading.Thread(
        target=_automatic_checkout_monitor,
        name="hotel-automatic-checkout",
        daemon=True
    )
    monitor.start()
    return monitor


start_automatic_checkout_monitor()

today = date.today()
now = datetime.now()

# Reset the new-booking inputs on the next rerun after a booking is saved.
# This runs before Streamlit creates the widgets, so changing their state is safe.
if st.session_state.pop("clear_reset_guest_ids_checkbox", False):
    st.session_state["confirm_reset_guest_ids"] = False

if st.session_state.pop("clear_new_booking_form", False):
    st.session_state["new_guest"] = ""
    st.session_state["new_contact"] = ""
    st.session_state["new_source"] = "Direct"
    st.session_state["new_room_type"] = "Standard"
    st.session_state["new_checkin"] = today
    st.session_state["new_checkin_time"] = now.time().replace(second=0, microsecond=0)
    st.session_state["new_nights"] = 1
    st.session_state["new_room_rate"] = float(DEFAULT_PRICES["Standard"])
    st.session_state["new_payment"] = "Pending"
    st.session_state["new_notes"] = ""

sync_booking_statuses(datetime.now().isoformat(timespec="seconds"))

st.title("🏨 Hotel Management Dashboard")
st.caption("Manage room bookings, guest check-in/check-out and hotel revenue.")

# Left-side section navigation. Each item is a button-style link that jumps
# to the matching section in the dashboard.
nav_items = [
    ("➕  New Booking", "new-booking"),
    ("📝  Manage Guests", "manage-guests"),
    ("💰  Other Revenue", "other-revenue"),
    ("🛏️  Room Availability", "room-availability"),
    ("📊  Dashboard", "dashboard"),
    ("🚪  Guest Check-out", "guest-checkout"),
    ("🧾  Order History", "order-history"),
    ("📚  Revenue Register", "revenue-register"),
    ("🗑️  Delete Booking", "delete-booking"),
    ("📥  Export Report", "export-report"),
    ("🔢  Reset Guest IDs", "reset-guest-ids"),
]

st.markdown("""<style>
section[data-testid="stSidebar"] a.hotel-nav-button {
    display: block;
    width: 100%;
    box-sizing: border-box;
    padding: 0.62rem 0.8rem;
    margin: 0.28rem 0;
    border: 1px solid rgba(128,128,128,0.35);
    border-radius: 0.55rem;
    text-decoration: none;
    font-size: 0.92rem;
    font-weight: 600;
    color: inherit;
    background: rgba(128,128,128,0.07);
    transition: background 0.15s ease, border-color 0.15s ease;
}
section[data-testid="stSidebar"] a.hotel-nav-button:hover {
    background: rgba(14,165,233,0.16);
    border-color: #0ea5e9;
}
</style>""", unsafe_allow_html=True)

with st.sidebar:
    st.markdown("## 🏨 Hotel Menu")
    st.caption("Navigate to a section")
    for label, anchor in nav_items:
        st.markdown(
            f'<a class="hotel-nav-button" href="#{anchor}">{label}</a>',
            unsafe_allow_html=True
        )
    st.divider()
    st.caption("Hotel Manager Dashboard")

if "booking_saved_message" in st.session_state:
    st.success(st.session_state.pop("booking_saved_message"))


# ==================================================
# NEW BOOKING
# ==================================================

st.markdown("<div id='new-booking'></div>", unsafe_allow_html=True)
st.header("➕ Add New Booking")


def update_new_room_price():
    category = st.session_state.new_room_type
    st.session_state.new_room_rate = float(DEFAULT_PRICES[category])


if "new_room_type" not in st.session_state:
    st.session_state.new_room_type = "Standard"

if "new_room_rate" not in st.session_state:
    st.session_state.new_room_rate = float(
        DEFAULT_PRICES[st.session_state.new_room_type]
    )


with st.expander("Enter Guest Booking Details", expanded=True):

    col1, col2, col3 = st.columns(3)

    guest = col1.text_input("Guest Name *", key="new_guest")
    contact = col2.text_input("Contact Number", key="new_contact")

    source = col3.selectbox(
        "Booking Source",
        [
            "Direct",
            "Walk-in",
            "Website",
            "Booking.com",
            "MakeMyTrip",
            "Agoda",
            "Other"
        ],
        key="new_source"
    )

    col1, col2, col3 = st.columns(3)

    room_type = col1.selectbox(
        "Room Category",
        list(ROOM_TYPES.keys()),
        key="new_room_type",
        on_change=update_new_room_price
    )

    col1, col2, col3 = st.columns(3)

    checkin = col1.date_input(
        "Check-in Date",
        today,
        key="new_checkin"
    )

    checkin_time = col2.time_input(
        "Check-in Time",
        value=now.time().replace(second=0, microsecond=0),
        key="new_checkin_time"
    )

    nights = col3.number_input(
        "Booking Duration (Days / Nights)",
        min_value=1,
        max_value=365,
        value=1,
        step=1,
        key="new_nights"
    )

    checkin_dt = datetime.combine(checkin, checkin_time)
    checkout_dt = checkin_dt + timedelta(days=int(nights))
    checkout = checkout_dt.date()

    col1, col2 = st.columns(2)

    room_rate = col1.number_input(
        "Room Price Per Night (₹)",
        min_value=0.0,
        step=100.0,
        key="new_room_rate"
    )

    payment = col2.selectbox(
        "Payment Status",
        ["Pending", "Partially Paid", "Paid", "Refunded"],
        key="new_payment"
    )

    notes = st.text_input("Booking Notes", key="new_notes")

    st.info(
        f"Selected category: {room_type} | "
        f"Default rate: ₹{DEFAULT_PRICES[room_type]:,.0f} per night | "
        f"Your selected rate: ₹{room_rate:,.0f} per night\n\n"
        f"Scheduled checkout: {checkout_dt.strftime('%d %b %Y, %I:%M %p')} "
        f"({int(nights) * 24} hours after check-in)"
    )

    st.metric(
        "Estimated Room Amount",
        f"₹{room_rate * int(nights):,.0f}"
    )

    if st.button("Save New Booking", type="primary", use_container_width=True):

        if not guest.strip():
            st.error("Please enter the guest name.")

        else:

            room = available_rooms(
                room_type,
                checkin_dt.isoformat(timespec="seconds"),
                checkout_dt.isoformat(timespec="seconds")
            )

            if room is None:

                st.error(
                    f"No {room_type} room is available for these dates."
                )

            else:

                booking_data = {
                    "checkin_date": checkin.isoformat(),
                    "checkout_date": checkout.isoformat(),
                    "checkin_at": checkin_dt.isoformat(timespec="seconds"),
                    "checkout_at": checkout_dt.isoformat(timespec="seconds"),
                    "room_number": room,
                    "guest_name": guest.strip(),
                    "guest_contact": contact.strip(),
                    "booking_source": source,
                    "room_type": room_type,
                    "nights": nights,
                    "room_rate": room_rate,
                    "room_revenue": room_rate * nights,
                    "food_revenue": 0,
                    "other_revenue": 0,
                    "payment_status": payment,
                    "booking_status": "Booked",
                    "notes": notes.strip()
                }

                add_booking(booking_data)

                st.session_state["booking_saved_message"] = (
                    f"Booking saved successfully. Assigned room: {room}. "
                    "The form has been cleared for the next guest."
                )
                st.session_state["clear_new_booking_form"] = True
                st.rerun()


# ==================================================
# LOAD DATA
# ==================================================

sync_booking_statuses(datetime.now().isoformat(timespec="seconds"))

bookings = pd.DataFrame(
    [dict(row) for row in get_bookings()]
)

charges = pd.DataFrame(
    [dict(row) for row in get_charges()]
)


# ==================================================
# EDIT BOOKING / MANUAL CHECK-IN / CHECK-OUT
# ==================================================

st.divider()
st.markdown("<div id='manage-guests'></div>", unsafe_allow_html=True)
st.header("📝 Manage Booking / Guest Check-in & Check-out")

if bookings.empty:

    st.info("No bookings available to edit.")

else:

    booking_options = {
        f"ID {int(row.entry_id)} | {row.guest_name} | Room {row.room_number} | {row.booking_status}":
        int(row.entry_id)

        for row in bookings.itertuples()
    }

    selected_label = st.selectbox(
        "Select booking to manage",
        list(booking_options.keys()),
        key="manage_booking_select"
    )

    selected_id = booking_options[selected_label]

    selected_booking = bookings[
        bookings["entry_id"] == selected_id
    ].iloc[0]

    with st.expander("Edit Guest Details and Booking Status", expanded=True):

        col1, col2, col3 = st.columns(3)

        edit_guest = col1.text_input(
            "Guest Name",
            value=str(selected_booking["guest_name"]),
            key=f"edit_guest_{selected_id}"
        )

        edit_contact = col2.text_input(
            "Contact Number",
            value=str(selected_booking["guest_contact"] or ""),
            key=f"edit_contact_{selected_id}"
        )

        edit_room_type = col3.selectbox(
            "Room Category",
            list(ROOM_TYPES.keys()),
            index=list(ROOM_TYPES.keys()).index(
                selected_booking["room_type"]
            ),
            key=f"edit_type_{selected_id}"
        )

        col1, col2, col3 = st.columns(3)

        stored_checkin_at = selected_booking.get("checkin_at")
        if not isinstance(stored_checkin_at, str) or not stored_checkin_at.strip():
            stored_checkin_at = str(selected_booking["checkin_date"]) + " 00:00:00"
        old_checkin_dt = pd.to_datetime(stored_checkin_at).to_pydatetime()
        old_checkin = old_checkin_dt.date()
        old_checkin_time = old_checkin_dt.time().replace(second=0, microsecond=0)
        old_nights = max(int(selected_booking["nights"] or 1), 1)

        edit_checkin = col1.date_input(
            "Check-in Date",
            old_checkin,
            key=f"edit_checkin_{selected_id}"
        )

        edit_checkin_time = col2.time_input(
            "Check-in Time",
            value=old_checkin_time,
            key=f"edit_checkin_time_{selected_id}"
        )

        edit_nights = col3.number_input(
            "Booking Duration (Days / Nights)",
            min_value=1,
            max_value=365,
            value=old_nights,
            step=1,
            key=f"edit_nights_{selected_id}"
        )

        edit_checkin_dt = datetime.combine(edit_checkin, edit_checkin_time)
        edit_checkout_dt = edit_checkin_dt + timedelta(days=int(edit_nights))
        edit_checkout = edit_checkout_dt.date()

        edit_rate = st.number_input(
            "Room Price Per Night (₹)",
            min_value=0.0,
            value=float(selected_booking["room_rate"] or 0),
            step=100.0,
            key=f"edit_rate_{selected_id}"
        )

        col1, col2 = st.columns(2)

        edit_payment = col1.selectbox(
            "Payment Status",
            ["Pending", "Partially Paid", "Paid", "Refunded"],
            index=[
                "Pending",
                "Partially Paid",
                "Paid",
                "Refunded"
            ].index(selected_booking["payment_status"]),
            key=f"edit_payment_{selected_id}"
        )

        edit_status = col2.selectbox(
            "Guest / Booking Status",
            BOOKING_STATUSES,
            index=BOOKING_STATUSES.index(
                selected_booking["booking_status"]
            ),
            key=f"edit_status_{selected_id}"
        )

        use_automatic = st.checkbox(
            "Use automatic date-based status updates",
            value=not bool(selected_booking["manual_status"]),
            key=f"auto_status_{selected_id}"
        )

        edit_notes = st.text_area(
            "Booking Notes",
            value=str(selected_booking["notes"] or ""),
            key=f"edit_notes_{selected_id}"
        )

        new_nights = int(edit_nights)

        st.caption(
            f"Scheduled checkout: {edit_checkout_dt.strftime('%d %b %Y, %I:%M %p')} "
            f"| New room amount: ₹{edit_rate * new_nights:,.0f}"
        )

        if st.button(
            "Save Booking Changes",
            type="primary",
            use_container_width=True
        ):

            if not edit_guest.strip():

                st.error("Guest name cannot be empty.")

            else:

                old_room_type = selected_booking["room_type"]
                old_room_number = selected_booking["room_number"]

                dates_or_category_changed = (
                    edit_room_type != old_room_type
                    or edit_checkin_dt != old_checkin_dt
                    or int(edit_nights) != old_nights
                )

                # Keep the old room if category and dates are unchanged.
                if dates_or_category_changed:

                    new_room_number = available_rooms(
                        edit_room_type,
                        edit_checkin_dt.isoformat(timespec="seconds"),
                        edit_checkout_dt.isoformat(timespec="seconds"),
                        exclude_entry_id=selected_id
                    )

                else:

                    new_room_number = old_room_number

                if new_room_number is None:

                    st.error(
                        f"No available {edit_room_type} room for the selected dates."
                    )

                else:

                    manual_flag = 0 if use_automatic else 1

                    new_status = edit_status

                    # If automatic status is selected, calculate status now.
                    if use_automatic:

                        if edit_status in ["Cancelled", "No-show"]:
                            new_status = edit_status

                        elif datetime.now() < edit_checkin_dt:
                            new_status = "Booked"

                        elif datetime.now() >= edit_checkout_dt:
                            new_status = "Checked-out"

                        else:
                            new_status = "Checked-in"

                    update_data = {
                        "guest_name": edit_guest.strip(),
                        "guest_contact": edit_contact.strip(),
                        "room_type": edit_room_type,
                        "room_number": new_room_number,
                        "checkin_date": edit_checkin.isoformat(),
                        "checkout_date": edit_checkout.isoformat(),
                        "checkin_at": edit_checkin_dt.isoformat(timespec="seconds"),
                        "checkout_at": edit_checkout_dt.isoformat(timespec="seconds"),
                        "nights": new_nights,
                        "room_rate": edit_rate,
                        "room_revenue": edit_rate * new_nights,
                        "payment_status": edit_payment,
                        "booking_status": new_status,
                        "manual_status": manual_flag,
                        "notes": edit_notes.strip()
                    }

                    update_booking(selected_id, update_data)

                    st.success(
                        f"Booking updated. Room assigned: {new_room_number}. "
                        f"Status: {new_status}"
                    )

                    st.rerun()


# ==================================================
# ADD OTHER REVENUE
# ==================================================

st.divider()
st.markdown("<div id='other-revenue'></div>", unsafe_allow_html=True)
st.header("💰 Add Other Revenue")

if not bookings.empty:

    eligible = bookings[
        ~bookings["booking_status"].isin(
            ["Cancelled", "No-show"]
        )
    ]

    if not eligible.empty:

        with st.form("extra_revenue_form", clear_on_submit=True):

            revenue_options = {
                f"{row.guest_name} | Room {row.room_number} | ID {row.entry_id}":
                int(row.entry_id)

                for row in eligible.itertuples()
            }

            selected_revenue_guest = st.selectbox(
                "Select Guest",
                list(revenue_options.keys())
            )

            col1, col2, col3 = st.columns(3)

            charge_date = col1.date_input(
                "Revenue Date",
                today
            )

            description = col2.text_input(
                "Revenue Description",
                placeholder="Laundry, restaurant, minibar, spa..."
            )

            amount = col3.number_input(
                "Amount (₹)",
                min_value=0.0,
                step=50.0
            )

            save_revenue = st.form_submit_button(
                "Save Other Revenue",
                type="primary",
                use_container_width=True
            )

            if save_revenue:

                if not description.strip() or amount <= 0:

                    st.error(
                        "Enter a description and an amount greater than zero."
                    )

                else:

                    add_charge(
                        revenue_options[selected_revenue_guest],
                        charge_date.isoformat(),
                        description.strip(),
                        amount
                    )

                    st.success("Other revenue added successfully.")

                    st.rerun()


# ==================================================
# ROOM AVAILABILITY
# ==================================================

st.divider()
st.markdown("<div id='room-availability'></div>", unsafe_allow_html=True)
st.header("🛏️ Live Room Availability")

inventory = []

for category in ROOM_TYPES:

    result = get_room_availability(
        category,
        datetime.now().isoformat(timespec="seconds")
    )

    inventory.append({
        "Room Category": category,
        "Total Rooms": result["total"],
        "Occupied": result["occupied"],
        "Available": result["available"],
        "Default Price / Night": f"₹{DEFAULT_PRICES[category]:,.0f}"
    })

inventory_df = pd.DataFrame(inventory)

st.dataframe(
    inventory_df,
    use_container_width=True,
    hide_index=True
)

total_rooms = inventory_df["Total Rooms"].sum()
occupied_rooms = inventory_df["Occupied"].sum()
available_total = inventory_df["Available"].sum()

c1, c2, c3 = st.columns(3)

c1.metric("Total Rooms", total_rooms)
c2.metric("Occupied Today", occupied_rooms)
c3.metric("Available Today", available_total)


# ==================================================
# REFRESH DATA FOR DASHBOARD
# ==================================================

sync_booking_statuses(datetime.now().isoformat(timespec="seconds"))

bookings = pd.DataFrame(
    [dict(row) for row in get_bookings()]
)

charges = pd.DataFrame(
    [dict(row) for row in get_charges()]
)

if bookings.empty:
    st.info("Add your first booking to see dashboard analytics.")
    st.stop()


bookings["checkin_date"] = pd.to_datetime(
    bookings["checkin_date"]
)

bookings["checkout_date"] = pd.to_datetime(
    bookings["checkout_date"]
)

if not charges.empty:

    extra = charges.groupby("entry_id")["amount"].sum()

    bookings["extra_revenue"] = (
        bookings["entry_id"].map(extra).fillna(0)
    )

else:

    bookings["extra_revenue"] = 0.0


bookings["total_revenue"] = (
    bookings["room_revenue"]
    + bookings["food_revenue"]
    + bookings["other_revenue"]
    + bookings["extra_revenue"]
)


# ==================================================
# DASHBOARD FILTERS
# ==================================================

st.divider()
st.markdown("<div id='dashboard'></div>", unsafe_allow_html=True)
st.header("📊 Hotel Performance Dashboard")

c1, c2, c3 = st.columns(3)

start_date = c1.date_input(
    "From Check-in Date",
    bookings["checkin_date"].min().date()
)

end_date = c2.date_input(
    "To Check-in Date",
    bookings["checkin_date"].max().date()
)

status_options = sorted(
    bookings["booking_status"].unique()
)

selected_statuses = c3.multiselect(
    "Booking Status",
    status_options,
    default=status_options
)

if start_date > end_date:
    st.error("Start date cannot be after end date.")
    st.stop()


filtered = bookings[
    bookings["checkin_date"].dt.date.between(
        start_date,
        end_date
    )
    & bookings["booking_status"].isin(selected_statuses)
]

active = filtered[
    ~filtered["booking_status"].isin(
        ["Cancelled", "No-show"]
    )
]


# ==================================================
# KPIs
# ==================================================

revenue = active["total_revenue"].sum()

paid_revenue = active.loc[
    active["payment_status"] == "Paid",
    "total_revenue"
].sum()

room_revenue = active["room_revenue"].sum()

extra_revenue = active["extra_revenue"].sum()

room_nights = active["nights"].sum()

cancelled = (
    filtered["booking_status"] == "Cancelled"
).sum()

cancellation_rate = (
    cancelled / len(filtered) * 100
    if len(filtered) else 0
)

st.subheader("Key Performance Indicators")

c1, c2, c3 = st.columns(3)

c1.metric("Total Bookings", len(filtered))
c2.metric("Total Revenue", f"₹{revenue:,.0f}")
c3.metric("Fully Paid Revenue", f"₹{paid_revenue:,.0f}")

c1, c2, c3 = st.columns(3)

c1.metric("Room Revenue", f"₹{room_revenue:,.0f}")
c2.metric("Additional Revenue", f"₹{extra_revenue:,.0f}")
c3.metric("Room Nights", int(room_nights))

c1, c2 = st.columns(2)

c1.metric("Cancellation Rate", f"{cancellation_rate:.1f}%")
c2.metric(
    "Current Occupancy",
    f"{occupied_rooms}/{total_rooms}"
)


# ==================================================
# CHARTS
# ==================================================

st.divider()
st.subheader("Revenue Analysis")

c1, c2 = st.columns(2)

with c1:

    # Show each room category in its own colour.
    category_revenue = (
        active.groupby("room_type", as_index=False)["total_revenue"]
        .sum()
        .rename(columns={"total_revenue": "Sales"})
    )

    room_category_colors = {
        "Standard": "#2563EB",
        "Deluxe": "#16A34A",
        "Suite": "#F59E0B",
        "Family": "#9333EA"
    }

    fig = px.bar(
        category_revenue,
        x="room_type",
        y="Sales",
        color="room_type",
        color_discrete_map=room_category_colors,
        category_orders={"room_type": ["Standard", "Deluxe", "Suite", "Family"]},
        title="Sales by Room Category",
        labels={"room_type": "Room Category", "Sales": "Sales (₹)"}
    )
    fig.update_layout(showlegend=False, xaxis_title="Room Category", yaxis_title="Sales (₹)")
    st.plotly_chart(fig, use_container_width=True)

with c2:

    # Only two slices: room revenue and all additional/extra revenue.
    composition = pd.DataFrame({
        "Revenue Type": ["Room Revenue", "Other Extra Revenue"],
        "Amount": [
            active["room_revenue"].sum(),
            (
                active["food_revenue"].sum()
                + active["other_revenue"].sum()
                + active["extra_revenue"].sum()
            )
        ]
    })
    composition = composition[composition["Amount"] > 0]

    if not composition.empty:
        fig = px.pie(
            composition,
            names="Revenue Type",
            values="Amount",
            hole=0.4,
            title="Room Revenue vs Other Extra Revenue"
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No revenue recorded for the selected filters yet.")

# Daily sales trend: bookings are attributed to their check-in date.
st.subheader("Daily Sales Trend")
daily_sales = (
    active.assign(sales_date=active["checkin_date"].dt.date)
    .groupby("sales_date", as_index=False)["total_revenue"]
    .sum()
    .rename(columns={"sales_date": "Date", "total_revenue": "Sales"})
    .sort_values("Date")
)

if not daily_sales.empty:
    fig = px.line(
        daily_sales,
        x="Date",
        y="Sales",
        markers=True,
        title="Sales by Date",
        labels={"Date": "Date", "Sales": "Sales (₹)"}
    )
    fig.update_traces(line={"color": "#0F766E", "width": 3}, marker={"size": 8})
    fig.update_layout(xaxis_title="Date", yaxis_title="Sales (₹)", hovermode="x unified")
    st.plotly_chart(fig, use_container_width=True)
else:
    st.info("No daily sales data is available for the selected filters.")


c1, c2 = st.columns(2)

with c1:

    category_data = (
        filtered.groupby("room_type")
        .size()
        .reset_index(name="Bookings")
    )

    room_category_colors = {
        "Standard": "#2563EB",
        "Deluxe": "#16A34A",
        "Suite": "#F59E0B",
        "Family": "#9333EA"
    }

    fig = px.bar(
        category_data,
        x="room_type",
        y="Bookings",
        color="room_type",
        color_discrete_map=room_category_colors,
        category_orders={"room_type": ["Standard", "Deluxe", "Suite", "Family"]},
        title="Bookings by Room Category",
        labels={"room_type": "Room Category", "Bookings": "Number of Bookings"}
    )

    st.plotly_chart(fig, use_container_width=True)


with c2:

    source_data = (
        filtered.groupby("booking_source")
        .size()
        .reset_index(name="Bookings")
    )

    booking_source_colors = {
        "Direct": "#2563EB",
        "Walk-in": "#16A34A",
        "Website": "#F59E0B",
        "Booking.com": "#9333EA",
        "MakeMyTrip": "#DC2626",
        "Agoda": "#0891B2",
        "Other": "#64748B"
    }

    # Use an explicit colour for each source so bars cannot inherit one shared colour.
    fig = px.bar(
        source_data,
        x="booking_source",
        y="Bookings",
        color="booking_source",
        color_discrete_map=booking_source_colors,
        title="Bookings by Source",
        labels={"booking_source": "Booking Source", "Bookings": "Number of Bookings"}
    )

    st.plotly_chart(fig, use_container_width=True)

# ==================================================
# BOOKING REGISTER + QUICK CHECKOUT
# ==================================================

st.divider()
st.header("📋 Booking Register")

display_columns = [
    "entry_id", "guest_name", "guest_contact", "room_number", "room_type",
    "checkin_date", "checkout_date", "nights", "room_rate", "room_revenue",
    "extra_revenue", "total_revenue", "payment_status", "booking_status"
]

st.dataframe(
    filtered[display_columns].sort_values("checkin_date", ascending=False),
    use_container_width=True,
    hide_index=True
)

st.markdown("<div id='guest-checkout'></div>", unsafe_allow_html=True)
st.subheader("🚪 Guest Check-out")
st.caption("Use the button beside a guest to manually check them out. Their room is released immediately.")

checkout_candidates = bookings[
    ~bookings["booking_status"].isin(["Checked-out", "Cancelled", "No-show"])
].sort_values("checkin_date", ascending=False)

if checkout_candidates.empty:
    st.info("There are no guests currently awaiting checkout.")
else:
    for guest_row in checkout_candidates.itertuples():
        guest_col, room_col, status_col, action_col = st.columns([3, 1.2, 1.5, 1.5])
        guest_col.write(f"**{guest_row.guest_name}**")
        guest_col.caption(f"Booking ID: {guest_row.entry_id}")
        room_col.write(f"Room **{guest_row.room_number}**")
        status_col.write(guest_row.booking_status)
        if action_col.button("Check Out", key=f"quick_checkout_{guest_row.entry_id}", use_container_width=True):
            changed = checkout_guest(int(guest_row.entry_id), datetime.now().isoformat(timespec="seconds"))
            if changed:
                st.success(f"{guest_row.guest_name} checked out successfully. Room {guest_row.room_number} is now available.")
            else:
                st.info("This guest has already been checked out or the booking is no longer active.")
            st.rerun()


# ==================================================
# COMPLETE ORDER HISTORY
# ==================================================

st.divider()
st.markdown("<div id='order-history'></div>", unsafe_allow_html=True)
st.header("🧾 Order History — All Bookings and Updates")
st.caption("This history shows all bookings, including checked-out, cancelled and past orders. Changes are saved in the database.")

history = bookings.copy()
history["checkin_date"] = pd.to_datetime(history["checkin_date"]).dt.date
history["checkout_date"] = pd.to_datetime(history["checkout_date"]).dt.date
if "actual_checkout_date" in history.columns:
    history["actual_checkout_date"] = pd.to_datetime(history["actual_checkout_date"], errors="coerce").dt.date

history_search = st.text_input("Search order history by guest, room number or booking ID", key="history_search")
history_statuses = st.multiselect(
    "Filter order history by status",
    sorted(history["booking_status"].dropna().unique().tolist()),
    default=sorted(history["booking_status"].dropna().unique().tolist()),
    key="history_status_filter"
)
history_view = history[history["booking_status"].isin(history_statuses)].copy()
if history_search.strip():
    term = history_search.strip().lower()
    history_view = history_view[
        history_view.apply(
            lambda r: term in str(r.get("guest_name", "")).lower()
            or term in str(r.get("room_number", "")).lower()
            or term in str(r.get("entry_id", "")).lower(),
            axis=1
        )
    ]

history_columns = [
    "entry_id", "guest_name", "guest_contact", "room_number", "room_type",
    "checkin_date", "checkout_date", "checkin_at", "checkout_at",
    "actual_checkout_date", "actual_checkout_at", "nights",
    "room_rate", "room_revenue", "extra_revenue", "total_revenue",
    "payment_status", "booking_status", "booking_source", "notes"
]
history_columns = [col for col in history_columns if col in history_view.columns]
st.write(f"Showing **{len(history_view)}** of **{len(history)}** orders")
st.dataframe(
    history_view[history_columns].sort_values("entry_id", ascending=False),
    use_container_width=True,
    hide_index=True
)

# ==================================================
# EXTRA REVENUE REGISTER
# ==================================================

st.divider()
st.markdown("<div id='revenue-register'></div>", unsafe_allow_html=True)
st.header("🧾 Additional Revenue Register")

if not charges.empty:

    charge_view = charges.merge(
        bookings[
            ["entry_id", "guest_name", "room_number"]
        ],
        on="entry_id",
        how="left"
    )

    st.dataframe(
        charge_view[
            [
                "charge_id",
                "charge_date",
                "guest_name",
                "room_number",
                "description",
                "amount"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )

else:

    st.info("No additional revenue recorded.")


# ==================================================
# DELETE BOOKING
# ==================================================


# ==================================================
# DELETE BOOKING ENTRIES
# ==================================================

st.divider()
st.markdown("<div id='delete-booking'></div>", unsafe_allow_html=True)
st.header("🗑️ Delete Booking Entries")

if not bookings.empty:

    booking_options = {
        f"ID {int(row.entry_id)} | {row.guest_name} | Room {row.room_number} | {row.booking_status}":
        int(row.entry_id)

        for row in bookings.itertuples()
    }

    selected_delete = st.selectbox(
        "Select entry to delete",
        list(booking_options.keys()),
        key="delete_booking_select"
    )

    delete_id = booking_options[selected_delete]

    selected_row = bookings[
        bookings["entry_id"] == delete_id
    ].iloc[0]

    st.warning(
        f"""
        Guest: {selected_row['guest_name']}

        Room: {selected_row['room_number']}

        Booking status: {selected_row['booking_status']}

        Room revenue: ₹{selected_row['room_revenue']:,.0f}
        """
    )

    confirm_delete = st.checkbox(
        "I confirm that I want to permanently delete this booking."
    )

    if st.button(
        "🗑️ Delete Selected Entry",
        type="primary",
        disabled=not confirm_delete,
        use_container_width=True
    ):

        remove_booking(int(delete_id))

        st.success(
            f"Booking ID {delete_id} deleted successfully."
        )

        st.rerun()

else:

    st.info("There are no booking entries to delete.")


# ==================================================
# RESET GUEST IDS
# ==================================================

st.divider()
st.markdown("<div id='reset-guest-ids'></div>", unsafe_allow_html=True)
st.header("🔢 Reset Guest IDs")
st.warning(
    "This will renumber every existing booking ID starting from 1. "
    "All guest bookings and their extra-revenue records will be kept, "
    "but IDs shown in old screenshots or exported reports will no longer match."
)
confirm_reset_ids = st.checkbox(
    "I understand that all existing guest IDs will change.",
    key="confirm_reset_guest_ids"
)
if st.button(
    "Reset Guest IDs to Start from 1",
    type="secondary",
    disabled=not confirm_reset_ids,
    use_container_width=True
):
    updated_count = reset_guest_ids()
    st.session_state["clear_reset_guest_ids_checkbox"] = True
    st.success(
        f"Guest IDs have been reset. {updated_count} booking(s) now use sequential IDs starting from 1."
    )
    st.rerun()


# ==================================================
# EXPORT EXCEL
# ==================================================

st.divider()
st.markdown("<div id='export-report'></div>", unsafe_allow_html=True)
st.header("📥 Export Hotel Report")

output = BytesIO()

with pd.ExcelWriter(
    output,
    engine="openpyxl"
) as writer:

    filtered[display_columns].to_excel(
        writer,
        index=False,
        sheet_name="Bookings"
    )

    inventory_df.to_excel(
        writer,
        index=False,
        sheet_name="Room Inventory"
    )

    if not charges.empty:

        charges.to_excel(
            writer,
            index=False,
            sheet_name="Other Revenue"
        )


st.download_button(
    "Download Hotel Excel Report",
    data=output.getvalue(),
    file_name="hotel_manager_report.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


if st.button("🔄 Refresh Dashboard"):
    st.rerun()
