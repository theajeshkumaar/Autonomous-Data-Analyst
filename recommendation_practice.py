def generate_recommendations(previous_sales, current_sales,
                             stock, records_verified):

    recommendations = []

    if current_sales < previous_sales:

        if not records_verified:
            recommendations.append("Verify sales records.")

        if stock == 0:
            recommendations.append("Investigate stock availability.")

        if not recommendations:
            recommendations.append(
                "Investigate customer demand and promotions."
            )

    elif current_sales > previous_sales:

        recommendations.append(
            "Investigate the reasons behind sales growth."
        )

        recommendations.append(
            "Analyse promotional campaign performance."
        )

        recommendations.append(
            "Review future inventory requirements."
        )

    else:
        recommendations.append(
            "Analyse city-wise sales performance."
        )

        recommendations.append(
            "Investigate hidden growth and decline across regions."
        )

        recommendations.append(
            "Identify and test successful marketing strategies."
        )

    return recommendations

products = [
    ("Headphones", 200, 50, 0, False),
    ("Speakers", 100, 250, 150, True),
    ("Keyboard", 100, 100, 50, True)
]

for name, previous, current, stock, verified in products:

    result = generate_recommendations(
        previous, current, stock, verified
    )

    print(f"\nPRODUCT: {name}")
    print("Total recommendations:", len(result))

    for number, item in enumerate(result, start=1):
        print(f"{number}. {item}")