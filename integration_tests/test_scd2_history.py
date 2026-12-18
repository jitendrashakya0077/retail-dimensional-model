"""The dimension has to keep history, not just declare that it does."""


def test_changed_customer_keeps_every_version(built):
    rows = built.q("""
        select city, valid_from, valid_to, is_current
        from marts.dim_customers
        where customer_id = 'C003'
        order by valid_from""")
    assert [r[0] for r in rows] == ["Jaipur", "Pune", "Indore"], rows
    # Each version closes exactly when the next one opens.
    assert rows[0][2] == rows[1][1]
    assert rows[1][2] == rows[2][1]
    assert rows[2][2] is None and rows[2][3] is True


def test_every_customer_has_exactly_one_current_version(built):
    bad = built.q("""
        select customer_id, count(*)
        from marts.dim_customers
        where is_current
        group by 1
        having count(*) <> 1""")
    assert bad == []


def test_status_change_is_captured_as_its_own_version(built):
    rows = built.q("""
        select status, valid_to
        from marts.dim_customers
        where customer_id = 'C012'
        order by valid_from""")
    assert [r[0] for r in rows] == ["active", "churned"]
    assert rows[0][1] is not None
    assert rows[1][1] is None


def test_version_count_matches_the_changes_in_the_source(built):
    # 30 customers, 6 attribute changes across batches 2 and 3.
    total = built.q("select count(*) from marts.dim_customers")[0][0]
    assert total == 36


def test_dimension_rows_with_no_validity_window_are_impossible(built):
    bad = built.q("""
        select customer_id from marts.dim_customers
        where valid_from is null or valid_from >= coalesce(valid_to, timestamp '9999-12-31')""")
    assert bad == []
