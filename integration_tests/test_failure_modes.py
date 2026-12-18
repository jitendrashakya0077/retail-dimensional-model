"""Bad data has to fail the build, and a rerun has to change nothing."""


def test_build_fails_loudly_on_a_bad_value(fresh):
    fresh.load(1)
    fresh.build()

    fresh.execute("""
        insert into raw.orders
        values ('O99999', 'C001', '2026-11-20 10:00:00', 1, 10.00, 'returned',
                '2026-11-20 10:05:00', '2026-11-20 10:06:00')""")

    result = fresh.dbt("build", check=False)
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "accepted_values" in output


def test_rerunning_without_new_data_changes_nothing(fresh):
    fresh.load(1)
    fresh.build()
    before = (fresh.checksum("marts.dim_customers"), fresh.checksum("marts.fct_orders"))

    fresh.build()

    after = (fresh.checksum("marts.dim_customers"), fresh.checksum("marts.fct_orders"))
    assert after == before


def test_loading_the_same_batch_twice_does_not_duplicate_customers(fresh):
    fresh.load(1)
    fresh.build()
    versions_before = fresh.q("select count(*) from marts.dim_customers")[0][0]

    fresh.load(1)
    fresh.build()

    assert fresh.q("select count(*) from marts.dim_customers")[0][0] == versions_before
