import numpy as np
import pandas as pd

from fussballdb.model.data import fill_xg_gaps


def test_missing_understat_xg_filled_from_football_data_scaled():
    df = pd.DataFrame({"hxg": [2.0, np.nan, np.nan], "axg": [1.0, np.nan, np.nan],
                       "hxg_fd": [1.5, 1.0, np.nan], "axg_fd": [1.5, 0.5, np.nan]})
    out = fill_xg_gaps(df)
    assert list(out["xg_ersatz"]) == [False, True, False]
    assert np.isclose(out.loc[1, "hxg"], 1.0) and np.isclose(out.loc[1, "axg"], 0.5)  # Verhältnis 3/3 = 1
    assert np.isnan(out.loc[2, "hxg"])  # ohne beide Quellen bleibt es leer
    assert "hxg_fd" not in out
