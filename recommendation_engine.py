"""Step 61.23: Suggest what to check after comparing completed units sold.

Import generate_recommendations in recommendation_data.py.
The function uses simple rules. A suggestion is a next step, not proof of a cause.
"""


def generate_recommendations(previous_sales, current_sales,
                             stock=None, records_verified=None):
    """Return a fresh list for one product. Use None for missing evidence.

    previous_sales and current_sales are unit counts for consecutive months.
    stock is the observed inventory count, when available.
    records_verified is True, False, or None if the status is unknown.
    """
    recommendations = []

    if current_sales < previous_sales:
        # Check the records and inventory independently. Both may need attention.
        if records_verified is None:
            recommendations.append("Check whether the sales records were verified.")
        elif records_verified is False:
            recommendations.append("Verify the sales records against the sales register.")

        # A missing stock count and a recorded zero mean different things.
        if stock is None:
            recommendations.append("Check inventory records for the sales period.")
        elif stock == 0:
            recommendations.append("Check when stock reached zero and compare it with the sales decline.")

        if not recommendations:
            recommendations.append("Compare product views, promotions and purchases across both months.")

    elif current_sales > previous_sales:
        recommendations.append("Investigate the reasons behind sales growth.")
        recommendations.append("Compare sales on promotion days with similar days without offers.")
        recommendations.append("Review future inventory requirements.")

    else:
        recommendations.append("Compare sales by city.")
        recommendations.append("Check whether gains in one city offset declines in another.")
        recommendations.append("Test promising marketing strategies in a small trial.")

    return recommendations
