import csv
import math
from pathlib import Path


_SCAN_COLUMNS = (
    "Digikrom Spectr.:0 (?)",
    "X (V)",
    "Y (V)",
    "R (V)",
)


def split_repeated_spectra_file(file_path: str | Path) -> list[Path]:
    """Split repeated wavelength/X/Y/R column groups into compatible scan files."""
    source = Path(file_path)
    with source.open("r", encoding="latin-1", newline="") as stream:
        lines = stream.readlines()

    header_index = None
    header_cells = None
    for index, line in enumerate(lines):
        cells = _parse_tsv_line(line)
        if (
            len(cells) >= 2 * len(_SCAN_COLUMNS)
            and len(cells) % len(_SCAN_COLUMNS) == 0
            and all(
                tuple(cells[offset:offset + len(_SCAN_COLUMNS)]) == _SCAN_COLUMNS
                for offset in range(0, len(cells), len(_SCAN_COLUMNS))
            )
        ):
            header_index = index
            header_cells = cells
            break

    if header_index is None or header_cells is None:
        return [source]

    column_count = len(header_cells)
    data_end = len(lines)
    for index in range(header_index + 1, len(lines)):
        cells = _parse_tsv_line(lines[index])
        if len(cells) != column_count:
            data_end = index
            break
        try:
            wavelength = float(cells[0])
        except ValueError:
            data_end = index
            break
        if not math.isfinite(wavelength):
            data_end = index
            break

    data_lines = lines[header_index + 1:data_end]
    populated_scans = []
    for offset in range(0, column_count, len(_SCAN_COLUMNS)):
        wavelengths = set()
        for line in data_lines:
            cells = _parse_tsv_line(line)
            try:
                wavelength = float(cells[offset])
            except (IndexError, ValueError):
                continue
            if math.isfinite(wavelength):
                wavelengths.add(wavelength)
        if len(wavelengths) > 1:
            populated_scans.append(offset)

    if not populated_scans:
        raise ValueError(f"No populated scan blocks found in {source}")

    output_dir = _create_output_directory(source)
    outputs = []
    for offset in populated_scans:
        scan_number = offset // len(_SCAN_COLUMNS) + 1
        output_path = output_dir / f"{source.stem}_scan_{scan_number}.txt"
        with output_path.open("w", encoding="latin-1", newline="") as stream:
            stream.writelines(lines[:header_index])
            stream.write(
                "\t".join(header_cells[offset:offset + len(_SCAN_COLUMNS)])
                + _line_ending(lines[header_index])
            )
            for line in data_lines:
                cells = _parse_tsv_line(line)
                scan_cells = cells[offset:offset + len(_SCAN_COLUMNS)]
                stream.write("\t".join(scan_cells) + _line_ending(line))
            stream.writelines(lines[data_end:])
        outputs.append(output_path)

    return outputs


def _parse_tsv_line(line: str) -> list[str]:
    return next(csv.reader([line.rstrip("\r\n")], delimiter="\t"))


def _line_ending(line: str) -> str:
    if line.endswith("\r\n"):
        return "\r\n"
    if line.endswith("\n"):
        return "\n"
    if line.endswith("\r"):
        return "\r"
    return ""


def _create_output_directory(source: Path) -> Path:
    base_name = f"{source.stem}_split_scans"
    suffix = 1
    while True:
        directory_name = base_name if suffix == 1 else f"{base_name}_{suffix}"
        output_dir = source.parent / directory_name
        try:
            output_dir.mkdir()
            return output_dir
        except FileExistsError:
            suffix += 1
