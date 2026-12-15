"""Format angka untuk teks berbahasa Indonesia (notifikasi, alasan level)."""


def format_number(value, decimals=None) -> str:
    """Angka gaya Indonesia: 6.000 atau 2.952,16."""
    value = float(value)
    if decimals is None:
        decimals = 0 if value.is_integer() else 2
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "_").replace(".", ",").replace("_", ".")
