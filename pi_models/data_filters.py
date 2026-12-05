"""Molecule filtering rule for exclude_digit_ids.

For molecules whose ID contains digits (variant numbers, e.g. VACHEM10.Nb.xyz):
- if the base name with the digits stripped (VACHEM.Nb.xyz) also exists in the
  data, that variant is excluded;
- otherwise one variant per base name is kept: suffix 01 first, then 10, and
  failing both the variant with the smallest numeric suffix;
- IDs whose formula itself contains digits (e.g. Co3PO.Co.xyz) have a single
  member per group and are therefore always kept.
"""

import re
from collections import defaultdict


def suffix_number(id_):
    """Return the numeric suffix string of an ID (code segment for standard
    variants, the whole ID otherwise)."""
    m = re.search(r"(\d+)", id_.split(".")[0])
    if m:
        return m.group(1)
    m = re.search(r"(\d+)", id_)
    return m.group(1) if m else "0"


def filter_digit_ids(df):
    """Filter df by the rule above (requires an ID column); returns the filtered DataFrame."""
    digit = df["ID"].str.contains(r"\d", na=False)
    if not digit.any():
        return df

    non_digit_ids = set(df.loc[~digit, "ID"])
    groups = defaultdict(list)
    for id_ in df.loc[digit, "ID"]:
        groups[re.sub(r"\d", "", id_)].append(id_)

    keep = set()
    for variants in groups.values():
        base = re.sub(r"\d", "", variants[0])
        if base in non_digit_ids:
            continue  # base name exists -> exclude all variants
        # no base name -> keep one per group: 01 > 10 > smallest numeric suffix
        keep.add(min(variants, key=lambda i: (
            suffix_number(i) != "01",
            suffix_number(i) != "10",
            int(suffix_number(i) or 0),
            i,
        )))
    return df[~digit | df["ID"].isin(keep)]
