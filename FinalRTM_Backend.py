import os
import json

# =========================================================
# ---------------- CONFIG ---------------------------------
# =========================================================

DATASET_CACHE_SUFFIX = "_dataset.json"
date = "UNKNOWN_DATE"

# =========================================================
# ---------------- DATASET BUILDER ------------------------
# =========================================================

def load_or_build_dataset(config_file):
    """
    Loads dataset from cache if present,
    otherwise builds from LDF and dumps it.
    """

    with open(config_file, "r") as f:
        lines = [l.strip() for l in f if l.strip()]

    customer = lines[0].split("=")[1].strip()
    module = lines[1].split("=")[1].strip()
    ldf_file = lines[2].split("=")[1].strip()

    dataset_file = f"{customer}_{module}{DATASET_CACHE_SUFFIX}"

    if os.path.exists(dataset_file):
        return load_dataset(dataset_file), customer, module

    dataset = build_dataset_from_ldf(ldf_file)
    dump_dataset(dataset, dataset_file)
    return dataset, customer, module


def build_dataset_from_ldf(ldf_file):
    """
    Builds:
    {
      frame_id: {
        Publisher,
        PayloadSize,
        Bytes: {
          byte_idx: { mask: signal_name }
        }
      }
    }
    """

    dataset = {}
    frames_started = False
    depth = 0
    current_frame = None

    with open(ldf_file, "r") as f:
        for line in f:
            stripped = line.strip()

            # Enter frames block
            if not frames_started:
                if stripped.lower().startswith("frames") and "{" in stripped:
                    frames_started = True
                    depth = 1
                continue

            depth += stripped.count("{")
            depth -= stripped.count("}")

            # -------- FRAME HEADER --------
            if "{" in stripped and ":" in stripped:
                header = stripped.replace("{", "").strip()
                _, right = header.split(":")

                parts = [p.strip() for p in right.split(",")]
                frame_id = int(parts[0])
                publisher = parts[1]
                payload_size = int(parts[2])

                dataset[frame_id] = {
                    "Publisher": publisher,
                    "PayloadSize": payload_size,
                    "Bytes": {}
                }
                current_frame = frame_id
                continue

            # -------- SIGNAL LINE --------
            if ";" in stripped and "," in stripped and current_frame is not None:
                sig, bit = stripped.replace(";", "").split(",")
                signal = sig.strip()
                bit_pos = int(bit.strip())

                byte_idx = bit_pos // 8
                bit_idx = bit_pos % 8
                mask = 1 << bit_idx

                dataset[current_frame]["Bytes"].setdefault(byte_idx, {})
                dataset[current_frame]["Bytes"][byte_idx][mask] = signal
                continue

            # -------- FRAME END --------
            if "}" in stripped:
                current_frame = None

            if depth == 0:
                break

    return dataset


def dump_dataset(dataset, filename):
    with open(filename, "w") as f:
        json.dump(dataset, f, indent=4)


def load_dataset(filename):
    with open(filename, "r") as f:
        raw = json.load(f)

    normalized = {}
    for fid, frame in raw.items():
        fid = int(fid)
        normalized[fid] = {
            "Publisher": frame["Publisher"],
            "PayloadSize": int(frame["PayloadSize"]),
            "Bytes": {
                int(b): {int(m): s for m, s in masks.items()}
                for b, masks in frame["Bytes"].items()
            }
        }
    return normalized

def errorOccured():
    pass

# =========================================================
# ---------------- LOG DECODER -----------------------------
# =========================================================

def decode_line(log_line, dataset):
    """
    Takes a raw log line and returns list of events:
    {
      date,
      frame_id,
      publisher,
      signal,
      error
    }
    """
    global date
    events = []
    if "DATE" in log_line:
        date = extract_date(log_line)
    
    else:
        date =date
    
    Time = extract_time(log_line)
    

    # ---------------- SLAVE NOT RESPONDING ----------------
    if "Error - Slave Not Responding" in log_line:
        parts = log_line.split()
        try:
            frame_id = int(parts[-3], 16)
            Time = extract_time(log_line) #todo issue 
            events.append({
                "date": date,
                "time": Time,
                "frame_id": frame_id,
                "signal": None,
                "error": "SLAVE_NOT_RESPONDING"
            })
            errorOccured()
        except:
            pass
        return events

    # ---------------- RX / TX FRAMES ----------------
    if " Rx " not in log_line and " Tx " not in log_line:
        return events

    parts = log_line.split()
    try:
        frame_id = int(parts[3], 16)
        dlc = int(parts[4])
        payload = [int(b, 16) for b in parts[5:5 + dlc]]
    except:
        return events

    if frame_id not in dataset:
        return events

    frame = dataset[frame_id]

    # -------- PAYLOAD SIZE CHECK --------
    if len(payload) != frame["PayloadSize"]:
        events.append({
            "date": date,
            "time": Time,
            "frame_id": frame_id,
            "publisher": frame["Publisher"],
            "signal": None,
            "error": "PAYLOAD_SIZE_MISMATCH"
        })
        errorOccured()
        return events

    # -------- SIGNAL DECODE --------
    for byte_idx, byte_val in enumerate(payload):
        if byte_val == 0:
            continue
        if byte_idx not in frame["Bytes"]:
            continue

        for mask, signal in frame["Bytes"][byte_idx].items():
            if byte_val & mask:
                events.append({
                    "date": date,
                    "time": Time,
                    "frame_id": frame_id,
                    "publisher": frame["Publisher"],
                    "signal": signal,
                    "error": classify_signal(signal)
                })
                errorOccured()

    return events


# =========================================================
# ---------------- CLASSIFIERS -----------------------------
# =========================================================

def classify_signal(signal):
    if signal is None:
        return None
    if signal.endswith("_Button_Fault"):
        return "SWITCH_BUTTON_FAULT"
    if "Voltage" in signal:
        return "POWER_FAULT"
    if "LIN" in signal:
        return "LIN_FAULT"
    return "SWITCH_ACTIVATED"


def extract_date(line):
    """
    Extracts only DATE (no seconds / ms)
    Example:
    15:12:2025 16:07:45:7047 → 2025-12-15
    """
    try:
        tokens = line.split()
        date_part = tokens[4]
        day, month, year = date_part.split(":")
        return f"{year}-{month.zfill(2)}-{day.zfill(2)}"
    except:
        return "UNKNOWN_DATE"

def extract_time(line):
    """
    Extracts only DATE (no seconds / ms)
    Example:
    16:07:45:7047 → 16:07
    """
    try:
        tokens = line.split()
        date_part = tokens[0]
        hour, min, *rest = date_part.split(":")
        return f"{hour}-{min.zfill(2)}"
    except:
        return "UNKNOWN_TIME"