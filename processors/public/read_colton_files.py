"""
Script Name: read_colton_files (rcf)
Author: Carter Shirley
Date: February 14, 2024
Description: You input the row number that is in the file "C:/Data/All Scan Notes.xlsx" and it will look up the file name and import the 
data and return back a dataframe with the raw data and the phased data.
"""

import pandas as pd
import numpy as np
import os
from utils.app_logger import logger
from utils.multi_scan_import import open_raw_text, raw_file_exists, raw_file_mtime
from processors.public.colton_math_functions import phase_data, phase_data_experiemnt

# module-level cache, keyed by (file path, lock-in choice)
_data_cache = {}
# phase angle (rad) phase_data used for each file read, same keys as _data_cache
_phase_angles = {}

#: Lock-in to read from a file recorded with two lock-ins (columns X810/Y810/R810
#: and X830/Y830/R830). "830" is the SR830 and was the only choice before.
DUAL_LOCK_IN_CHOICES = ("830", "810")
DEFAULT_DUAL_LOCK_IN = "830"


def check_dual_lock_in(lock_in) -> str:
    """Return the lock-in choice as "830" or "810"; raise ValueError otherwise.

    Accepts "830", "810", "SR830", "SR810" (any case) or the numbers 830/810.
    """
    text = str(lock_in).strip().upper().removeprefix("SR")
    if text not in DUAL_LOCK_IN_CHOICES:
        raise ValueError(
            f"Unknown lock-in {lock_in!r} for a two-lock-in file; choose one of {DUAL_LOCK_IN_CHOICES}."
        )
    return text



'''
read_trans_data reads in the data and phases in accordance to the way the data is outputted.
'''
def read_data_simple(file_path, lock_in=DEFAULT_DUAL_LOCK_IN):
    """
    Loads data and returns a dictionary of raw NumPy arrays.
    This is much less 'complicated' than passing DataFrames around.

    lock_in: which lock-in to use when the file holds two ("830" for the
    SR830, "810" for the SR810); its X, Y, R columns are returned as
    "X (V)", "Y (V)", "R (V)". Ignored for single-lock-in files.
    """
    lock_in = check_dual_lock_in(lock_in)
    # file_path may be a plain file or a multi-scan reference '<file>|scan<N>'
    if not raw_file_exists(file_path):
        return None

    # Check modification time to see if file has changed since last load
    mtime = raw_file_mtime(file_path)
    cache_key = (file_path, lock_in)
    if cache_key in _data_cache:
        cached_mtime, cached_data = _data_cache[cache_key]
        if cached_mtime == mtime:
            return cached_data

    try:
        # 1. Detect Header
        # Use 'latin-1' for initial read to avoid decoding errors with unknown characters
        with open_raw_text(file_path) as f:
            first_chunk = f.read(4000)
        
        is_double = False
        # Detect if we have 2 lock-ins or 1
        if "X810 (V)" in first_chunk:
            is_double = True
            header_str = "Digikrom Spectr.:0 (?)\tX810 (V)\tY810 (V)\tR810 (V)\tX830 (V)\tY830 (V)\tR830 (V)"
            logger.info(f"Detected 2 lock-ins in file: {file_path}")
        elif "X (V)" in first_chunk and "Digikrom" in first_chunk:
            header_str = "Digikrom Spectr.:0 (?)\tX (V)\tY (V)\tR (V)"
        elif "F (Hz)" in first_chunk and "Z" in first_chunk:
            # Look for exact F (Hz) line if possible, or just provide the known string
            # Based on the image, headers are separated by tabs or spaces.
            # We'll let read_data_with_dynamic_header find the line containing F (Hz)
            header_str = "F (Hz)"
        else:
            # Fallback for other data types (like PMT or CCD)
            header_str = None 

        # 2. Load into temporary DataFrame
        if header_str:
            df = read_data_with_dynamic_header(file_path, header=header_str)
        else:
            # Generic load if header detection fails
            with open_raw_text(file_path) as f:
                df = pd.read_csv(f, sep='\t', skiprows=15, skipfooter=3, engine='python')
            logger.warning(f"Could not detect header, loaded with generic settings. File: {file_path}")
        
        # 3. Two lock-ins: keep the chosen one's columns under generic labels
        if is_double:
            wl_col = "Digikrom Spectr.:0 (?)"
            cols = [f"X{lock_in} (V)", f"Y{lock_in} (V)", f"R{lock_in} (V)"]
            df = df[[wl_col, *cols]].copy()
            df.columns = [wl_col, "X (V)", "Y (V)", "R (V)"]
            logger.info(f"Using the SR{lock_in} columns of the two-lock-in file {file_path}")

        # 4. Phase the data while it is still a DataFrame
        # Ensure 'X (V)' and 'Y (V)' exist before phasing
        if "X (V)" in df.columns and "Y (V)" in df.columns:
            df = phase_data(df)
            _phase_angles[cache_key] = df.attrs.get("phase_angle_rad")
        else:
            logger.warning(f"Skipping phasing for {file_path}: 'X (V)' or 'Y (V)' columns not found after initial load. Columns: {df.columns.tolist()}")

        # 5. Convert to a simple dictionary of NumPy arrays
        data_dict = {col: df[col].to_numpy() for col in df.columns}

        _data_cache[cache_key] = (mtime, data_dict)
        return data_dict
    except Exception as e:
        logger.exception(f"Error in read_data_simple for file: {file_path}")
        return None


# '''
# read_voltage_series_data reads in the data and phases all off the voltages at once. It then seperates all of the voltages into a different data frames
# and outputs them all in a dictionary with the voltage as the dictionary keys.
# '''
# def read_voltage_series_data(excel_row, sample = False):
#     filename, sample_name = get_filename(excel_row, excel_filename = 'C:/Data/All Scan Notes New.xlsx', remote=False)
    
#     # Removes the error by having the "Check Status.vi" be replaced
#     # delete_line(filename, 5)
#     data = read_data_with_dynamic_header(filename, header='O-scope 2024B:0 (?)	Digikrom Spectr.:0 (?)	X (V)	Y (V)	R (V)')

#     # Phases the data and makes another column with the phased data 
#     data = phase_data(data)
    
#     # Finds all of the voltages that were scanned over in the data
#     voltages = np.int16(np.unique(data['O-scope 2024B:0 (?)']))

#     # Initialize an empty dictionary
#     data_by_voltage = {}

#     # Making a dictionary variable for each voltage
#     for voltage in voltages:
#         data_by_voltage[voltage] = data[data['O-scope 2024B:0 (?)'].isin([voltage])]

#     print(data_by_voltage)
#     if sample:
#         # Gives the same_name of the data 
#         return data_by_voltage, sample_name
    
#     # Returns the data by voltage and a list of voltages to unpack the dictionary
#     return data_by_voltage

def recorded_phase_angle_deg(file_path, lock_in=DEFAULT_DUAL_LOCK_IN):
    """Phase angle (deg) phase_data applied to a file; None if it has no X and Y.

    Reads the file if it is not in the cache. Raises FileNotFoundError if the
    file does not exist.
    """
    lock_in = check_dual_lock_in(lock_in)
    key = (file_path, lock_in)
    if key not in _phase_angles:
        if not raw_file_exists(file_path):
            raise FileNotFoundError(f"Scan file not found: {file_path}")
        read_data_simple(file_path, lock_in=lock_in)
    angle = _phase_angles.get(key)
    return None if angle is None else float(np.degrees(angle))


'''
This function reads in the data by looking at the "Digikrom Spectr.:0 (?)	X810 (V)	Y810 (V)	R810 (V)	X830 (V)	Y830 (V)	R830 (V)" before the data headers
'''
def _detect_delimiter(file_path):
    with open_raw_text(file_path) as f:
        for line in f:
            if not line.strip():
                continue
            if "," in line and "\t" not in line:
                return ","
            if "\t" in line:
                return "\t"
            break
    return ","


def read_data_with_dynamic_header(file_path, header):
    header_index = None
    delimiter = _detect_delimiter(file_path)

    # Efficiently find the header without loading the whole file into strings
    with open_raw_text(file_path) as f:
        for i, line in enumerate(f):
            if header in line:
                header_index = i
                break

    if header_index is None:
        raise ValueError("Could not find header row")

    # Read the data into a DataFrame, skipping unnecessary lines
    with open_raw_text(file_path) as f:
        df = pd.read_csv(f, skiprows=header_index, sep=delimiter, dtype=np.float64, engine='python', skipfooter=3)
    return df


def read_voltage_series_data(file_path):
    """Read an Oscope scan and return one phased DataFrame per measured voltage."""
    header_line = None
    header_index = None
    with open(file_path, "r", encoding="latin-1", errors="ignore") as f:
        for index, line in enumerate(f):
            lowered = line.lower()
            if "scope" in lowered and "spectr" in lowered and "x (v)" in lowered and "y (v)" in lowered:
                header_line = line.rstrip("\r\n")
                header_index = index
                break

    if header_line is None or header_index is None:
        raise ValueError(f"No Oscope voltage-series header found in {file_path}")

    delimiter = "\t" if "\t" in header_line else ","
    data = pd.read_csv(
        file_path,
        skiprows=header_index,
        sep=delimiter,
        dtype=np.float64,
        engine="python",
        skipfooter=3,
    )
    scope_column = next((column for column in data.columns if "scope" in column.lower()), None)
    if scope_column is None:
        raise ValueError(f"Oscope voltage column not found in {file_path}")

    required_columns = {"Digikrom Spectr.:0 (?)", "X (V)", "Y (V)"}
    missing_columns = required_columns.difference(data.columns)
    if missing_columns:
        raise ValueError(
            f"Missing required Oscope columns in {file_path}: {sorted(missing_columns)}"
        )

    phased_data = phase_data(data)
    voltage_data = {
        float(voltage): voltage_frame.copy()
        for voltage, voltage_frame in phased_data.groupby(scope_column, sort=True)
    }
    for frame in voltage_data.values():  # one angle for the whole file
        frame.attrs["phase_angle_rad"] = phased_data.attrs.get("phase_angle_rad")
    if not voltage_data:
        raise ValueError(f"No numeric Oscope voltages found in {file_path}")
    return voltage_data
