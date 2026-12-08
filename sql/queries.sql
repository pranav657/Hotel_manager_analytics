-- Revenue by room type
SELECT room_type, SUM(room_revenue+food_revenue+other_revenue) AS revenue
FROM hotel_sales WHERE booking_status NOT IN ('Cancelled','No-show')
GROUP BY room_type ORDER BY revenue DESC;

-- Revenue by booking source
SELECT booking_source, COUNT(*) AS bookings,
SUM(room_revenue+food_revenue+other_revenue) AS revenue
FROM hotel_sales WHERE booking_status NOT IN ('Cancelled','No-show')
GROUP BY booking_source ORDER BY revenue DESC;
