"""A fact must resolve to the dimension version that was true when it happened."""


def test_late_orders_resolve_to_the_historical_version(built):
    late = built.q("""
        select order_id, order_ts, customer_city_at_order
        from marts.fct_orders
        where is_late_arriving and order_id like 'O9%'
        order by order_id""")
    assert len(late) == 3, late

    first_city = built.q("""
        select city from marts.dim_customers
        where customer_id = 'C003' order by valid_from limit 1""")[0][0]
    current_city = built.q("""
        select city from marts.dim_customers
        where customer_id = 'C003' and is_current""")[0][0]
    assert first_city != current_city
    assert {row[2] for row in late} == {first_city}


def test_corrections_are_also_flagged_as_late(built):
    # Three late arrivals plus two corrections: five rows arrived more than a
    # day after the business timestamp on the event.
    assert built.q("""
        select count(*) from marts.fct_orders where is_late_arriving""")[0][0] == 5


def test_late_order_keeps_its_business_date(built):
    rows = built.q("""
        select order_date from marts.fct_orders where order_id = 'O90001'""")
    assert str(rows[0][0]) == "2026-11-20"


def test_correction_supersedes_the_earlier_row(built):
    rows = built.q("""
        select quantity, ingested_at from marts.fct_orders where order_id = 'O00042'""")
    assert len(rows) == 1
    assert rows[0][0] == 9
    assert str(rows[0][1]).startswith("2026-12-16")


def test_no_order_is_lost_between_staging_and_the_fact_table(built):
    assert built.q("select count(*) from staging.stg_orders")[0][0] == 183
    assert built.q("select count(*) from marts.fct_orders")[0][0] == 183
