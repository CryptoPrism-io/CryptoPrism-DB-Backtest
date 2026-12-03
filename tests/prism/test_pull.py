import pandas as pd

from prism.pull import load_csv_to_parquet, news_sql, ohlcv_sql, onchain_sql, pit_dmv_sql


def test_every_query_is_a_plain_select():
    for sql in [ohlcv_sql(2019), pit_dmv_sql(2019), news_sql(), onchain_sql()]:
        assert sql.lstrip().upper().startswith("SELECT")
        for word in ("INSERT", "UPDATE", "DELETE", "CREATE", "DROP", "ALTER", "TRUNCATE"):
            assert word not in sql.upper()


def test_ohlcv_sql_takes_one_year_by_utc_date():
    sql = ohlcv_sql(2019)
    assert "'2019-01-01'" in sql and "'2020-01-01'" in sql
    assert "AT TIME ZONE 'UTC'" in sql
    assert "symbol" in sql


def test_loader_keeps_one_row_per_key_and_counts_drops(tmp_path):
    csv = tmp_path / "x.csv"
    csv.write_text("slug,date,close\nbitcoin,2019-01-01,1\nbitcoin,2019-01-01,1\nbitcoin,2019-01-02,2\n")
    out = tmp_path / "x.parquet"
    dropped = load_csv_to_parquet(csv, out, ["slug", "date"])
    assert dropped == 1
    df = pd.read_parquet(out)
    assert len(df) == 2
    assert str(df["date"].dtype).startswith("datetime64")


def test_loader_keeps_the_later_stamp_whatever_the_input_order(tmp_path):
    for name, rows in {"a": ["early", "late"], "b": ["late", "early"]}.items():
        stamps = {"early": "2019-01-01 10:00:00", "late": "2019-01-01 23:59:59"}
        csv = tmp_path / f"{name}.csv"
        csv.write_text("slug,date,stamp,close\n" + "".join(f"bitcoin,2019-01-01,{stamps[r]},{1 if r == 'early' else 2}\n" for r in rows))
        out = tmp_path / f"{name}.parquet"
        assert load_csv_to_parquet(csv, out, ["slug", "date"], stamp="stamp") == 1
        assert pd.read_parquet(out)["close"].tolist() == [2]


def test_every_order_by_ends_in_its_tiebreaker():
    # (sql, tiebreak). pit_dmv has no per-row id: (slug, date, methodology_version) is unique (checked on the DB).
    for sql, tie in [
        (ohlcv_sql(2019), "timestamp, id"),
        (pit_dmv_sql(2019), "date, methodology_version"),
        (news_sql(), "timestamp, id"),
        (onchain_sql(), "score_date, id"),
    ]:
        assert sql.split("ORDER BY ")[1].endswith(tie)


def test_loader_keeps_na_like_slugs_and_symbols_as_text(tmp_path):
    csv = tmp_path / "x.csv"
    csv.write_text("slug,symbol,date,close\nNA,null,2019-01-01,NA\nnone,NaN,2019-01-02,1\n")
    out = tmp_path / "x.parquet"
    load_csv_to_parquet(csv, out, ["slug", "date"])
    df = pd.read_parquet(out)
    assert df["slug"].tolist() == ["NA", "none"] and df["symbol"].tolist() == ["null", "NaN"]
    assert pd.isna(df["close"].iloc[0])
