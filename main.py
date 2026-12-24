import math
import json
import math
import logging
from datetime import datetime

logging.basicConfig(
    filename="inventory_audit.log",
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)


class InventoryAudit:
    VALID_TYPES = [
        "PURCHASE", "RETURN_IN", "CONSUMPTION",
        "WASTAGE", "RETURN_OUT", "DAMAGE",
        "EXPIRED", "THEFT", "ADJUSTMENT_IN",
        "ADJUSTMENT_OUT"
    ]
    UNIT_TO_BASE = {
        "KG": ("MASS", 1.0), "KGS": ("MASS", 1.0), "G": ("MASS", 0.001),
        "GM": ("MASS", 0.001), "GRAM": ("MASS", 0.001), "GRAMS": ("MASS", 0.001),
        "MG": ("MASS", 0.000001), "L": ("VOLUME", 1.0), "LT": ("VOLUME", 1.0),
        "LTR": ("VOLUME", 1.0), "LTRS": ("VOLUME", 1.0), "LITER": ("VOLUME", 1.0),
        "LITERS": ("VOLUME", 1.0), "LITRE": ("VOLUME", 1.0), "LITRES": ("VOLUME", 1.0),
        "ML": ("VOLUME", 0.001), "PC": ("COUNT", 1.0), "PCS": ("COUNT", 1.0),
        "PIECE": ("COUNT", 1.0), "PIECES": ("COUNT", 1.0), "UNIT": ("COUNT", 1.0),
        "UNITS": ("COUNT", 1.0),
    }
    DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d"]
    FLOAT_TOLERANCE = 1e-6
    MIN_CONSUMPTION_SPIKE = 1.0
    LOSS_REASONS = [
        "Physical count ({physical}) is {shortage} below expected ({expected}); could reflect unlogged prep waste, spoilage, or shrinkage.",
        "Counted stock ({physical}) trails expected ({expected}) by {shortage}; check kitchen usage logs, damaged goods, or unauthorized removal.",
        "Shortfall of {shortage} between expected ({expected}) and physical ({physical}); may point to missed consumption entries, expiry, or pilferage.",
        "On-hand stock ({physical}) sits {shortage} under expected ({expected}); investigate unrecorded waste, handling damage, or missing POS deductions."
    ]
    LOSS_ACTIONS = [
        "Recount shelf/cold-room stock, cross-check kitchen waste logs, and review shift handovers.",
        "Verify physical count, audit prep/portion sheets, and check storage for expired or damaged units.",
        "Conduct a spot recount, reconcile recipe/consumption entries, and investigate potential shrinkage.",
        "Confirm on-hand inventory, review recent delivery/waste records, and tighten stock access controls."
    ]
    NO_HISTORY_REASONS = [
        "No transactions recorded for this item during the audit period.",
        "Item appears on physical stock without any matching movement entries.",
        "Zero transaction activity logged; may indicate an unrecorded count or inactive item.",
        "No purchases, usage, or adjustments found for this registered item."
    ]
    NO_HISTORY_ACTIONS = [
        "Check whether transactions are missing or if the item was idle.",
        "Verify POS/purchasing exports and confirm whether stock moved without entry.",
        "Confirm item status with store lead and check for unposted daily logs.",
        "Review recent transaction batches to ensure no rows were filtered or skipped."
    ]
    WASTAGE_TEMPLATES = [
        ("Logged waste volume totals {qty} for this item.", "Review prep trimmings, batch sizing, and line-handling habits."),
        ("Recorded kitchen wastage comes to {qty}.", "Check cooking overproduction, holding times, and station waste logs."),
        ("Wastage entries sum to {qty} across recorded transactions.", "Audit prep procedures and verify whether portion waste is rising."),
        ("Total reported waste for this item stands at {qty}.", "Inspect prep stations and confirm waste reasons are tagged accurately."),
    ]
    DAMAGE_TEMPLATES = [
        ("Damaged stock recorded at {qty} units/weight.", "Inspect cold/dry storage shelves, packaging strength, and handling."),
        ("Reported damage totals {qty} for this item.", "Check delivery unloading care, stacking height, and storage conditions."),
        ("Cumulative damaged quantity logged is {qty}.", "Review bin placement, moisture/temperature exposure, and staff handling."),
        ("Damage logs show {qty} affected by physical or handling damage.", "Tighten transport/storage care and check crates or bags on arrival."),
    ]
    EXPIRY_TEMPLATES = [
        ("Expired inventory logged at {qty}.", "Enforce FIFO rotation and check date labels during receiving."),
        ("Total expired stock recorded is {qty}.", "Review shelf-life tracking, order quantities, and front-to-back rotation."),
        ("Expiry entries add up to {qty} for this item.", "Audit par levels against daily usage and verify FEFO/FIFO compliance."),
        ("Logged expiration volume reaches {qty}.", "Check batch dates on storage racks and reduce over-ordering."),
    ]
    THEFT_TEMPLATES = [
        ("Recorded theft/shrinkage incident totals {qty}.", "Investigate the logged incident, review CCTV/access, and tighten controls."),
        ("Theft entries sum to {qty} for this item.", "Follow up on incident reports and restrict back-of-house stock access."),
        ("Logged theft quantity stands at {qty}.", "Audit shift logs around the incident and verify high-value stock counts."),
        ("Reported theft volume totals {qty}.", "Review security controls, delivery sign-offs, and incident documentation."),
    ]

    def __init__(self):
        self.transactions = []
        self.stock = {}
        self.expected = {}
        self.display_names = {}
        self.incompatible_items = set()
        self.report = []
        self.severity_count = {"HIGH": 0, "MEDIUM": 0, "LOW": 0}

    def normalize_key(self, name):
        return " ".join((name or "").strip().split()).lower()

    def register_display_name(self, raw_name):
        key = self.normalize_key(raw_name)
        cleaned = " ".join((raw_name or "").strip().split())
        if key and key not in self.display_names:
            self.display_names[key] = cleaned or key
        return key

    def get_display_name(self, key):
        return self.display_names.get(key, key or "Unknown")

    def normalize_unit(self, unit_text):
        cleaned = (unit_text or "").strip().upper()
        if not cleaned:
            return ""
        if cleaned in self.UNIT_TO_BASE:
            dimension, _ = self.UNIT_TO_BASE[cleaned]
            return {"MASS": "KG", "VOLUME": "L", "COUNT": "PCS"}[dimension]
        return cleaned

    def convert_to_base_unit(self, quantity, unit_text):
        cleaned = (unit_text or "").strip().upper()
        if not cleaned:
            return quantity, "", None, True
        if cleaned in self.UNIT_TO_BASE:
            dimension, factor = self.UNIT_TO_BASE[cleaned]
            base_unit = {"MASS": "KG", "VOLUME": "L", "COUNT": "PCS"}[dimension]
            return quantity * factor, base_unit, dimension, True
        return quantity, cleaned, "CUSTOM", False

    def parse_date(self, date_text):
        cleaned = str(date_text or "").strip()
        if not cleaned:
            return None, None, "MISSING"
        for fmt in self.DATE_FORMATS:
            try:
                dt = datetime.strptime(cleaned, fmt)
                return dt.strftime("%Y-%m-%d"), dt, "VALID"
            except ValueError:
                continue
        return None, None, "INVALID"

    def is_empty_record(self, record):
        if not isinstance(record, dict):
            return True
        for value in record.values():
            if value is not None and str(value).strip():
                return False
        return True

    def validate_quantity(self, value):
        try:
            if isinstance(value, bool):
                return None
            quantity = float(value)
            if not math.isfinite(quantity) or quantity <= 0:
                return None
            return quantity
        except (ValueError, TypeError):
            return None

    def get_unique_items(self, first, second):
        unique = []
        for item in first + second:
            found = False
            for existing in unique:
                if existing == item:
                    found = True
                    break
            if not found:
                unique.append(item)
        return unique

    def add_issue(
        self, issue, item, expected="", physical="", difference="",
        severity="MEDIUM", reason="", action=""
    ):
        display_item = (
            self.get_display_name(self.normalize_key(item))
            if item != "Unknown" else "Unknown"
        )
        record = {
            "Issue": issue, "Item": display_item, "Expected Stock": expected,
            "Physical Stock": physical, "Difference": difference, "Severity": severity,
            "Possible Reason": reason, "Recommended Action": action
        }
        self.report.append(record)
        self.severity_count[severity] += 1
        logging.warning("%s | %s | %s | %s", issue, display_item, severity, reason)

    def read_transactions(self):
        seen_ids = {}
        seen_records = {}
        try:
            with open("transactions.json", "r", encoding="utf-8-sig") as file:
                data = json.load(file)
            if not isinstance(data, list):
                raise ValueError("transactions.json must contain a JSON list of records")
            required = ["id", "item", "type", "quantity"]
            for index, record in enumerate(data, start=1):
                if self.is_empty_record(record):
                    continue
                for column in required:
                    if column not in record:
                        raise ValueError(f"Missing transaction field: {column}")
                raw_item = str(record.get("item") or "")
                item_key = self.register_display_name(raw_item)
                display_item = self.get_display_name(item_key)
                try:
                    tid = str(record.get("id") or "").strip()
                    ttype = str(record.get("type") or "").strip().upper()
                    quantity_val = record.get("quantity")
                    raw_date = str(record.get("date") or "").strip()
                    raw_unit = str(record.get("unit") or "").strip().upper()
                    if not tid or not item_key or not ttype:
                        raise ValueError("Missing transaction details")
                    if quantity_val is None or str(quantity_val).strip() == "":
                        raise ValueError("Invalid quantity")
                    quantity = self.validate_quantity(quantity_val)
                    if quantity is None:
                        raise ValueError("Invalid quantity")
                    if ttype not in self.VALID_TYPES:
                        raise ValueError("Invalid transaction type")
                    norm_date, parsed_dt, date_status = self.parse_date(raw_date)
                    if date_status == "MISSING":
                        self.add_issue(
                            "MISSING TRANSACTION DATE", display_item, severity="LOW",
                            reason=f"Record #{index} (ID {tid}) has no date.",
                            action="Add a valid transaction date for accurate audit trails."
                        )
                    elif date_status == "INVALID":
                        self.add_issue(
                            "INVALID TRANSACTION DATE", display_item, severity="MEDIUM",
                            reason=f"Record #{index} (ID {tid}) has unparseable date '{raw_date}'.",
                            action="Standardize date format (e.g., YYYY-MM-DD)."
                        )
                    if tid in seen_ids:
                        self.add_issue(
                            "DUPLICATE TRANSACTION ID", display_item, severity="HIGH",
                            reason="Repeated ID: " + tid,
                            action="Verify and remove accidental duplicate."
                        )
                        continue
                    seen_ids[tid] = True
                    signature_date = norm_date if norm_date is not None else raw_date
                    norm_unit = self.normalize_unit(raw_unit)
                    converted_qty, _, _, _ = self.convert_to_base_unit(quantity, raw_unit)
                    signature = (
                        item_key, ttype, round(converted_qty, 6), signature_date, norm_unit
                    )
                    if signature in seen_records:
                        self.add_issue(
                            "POSSIBLE DUPLICATE TRANSACTION", display_item, severity="MEDIUM",
                            reason=(
                                f"Record #{index} (ID {tid}) matches an earlier "
                                f"transaction ({item_key}, {ttype}, {quantity} {raw_unit or norm_unit}, "
                                f"{signature_date or 'no date'}) and was excluded "
                                f"from stock calculation."
                            ),
                            action="Verify original transaction records and remove if duplicate."
                        )
                        continue
                    seen_records[signature] = True
                    self.transactions.append({
                        "id": tid, "item": item_key, "type": ttype, "quantity": quantity,
                        "raw_unit": raw_unit, "date": norm_date, "raw_date": raw_date,
                        "parsed_dt": parsed_dt, "row_number": index
                    })
                except (ValueError, TypeError) as error:
                    self.add_issue(
                        "INVALID TRANSACTION", display_item if item_key else "Unknown",
                        severity="HIGH", reason=f"Record #{index}: {error}",
                        action="Correct the transaction record."
                    )
        except FileNotFoundError:
            raise FileNotFoundError("transactions.json not found")
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid JSON in transactions.json: {error}")
        logging.info("Transactions loaded: %d", len(self.transactions))

    def read_stock(self):
        try:
            with open("physical_stock.json", "r", encoding="utf-8-sig") as file:
                data = json.load(file)
            if not isinstance(data, list):
                raise ValueError("physical_stock.json must contain a JSON list of records")
            required = ["item", "opening", "physical"]
            for index, record in enumerate(data, start=1):
                if self.is_empty_record(record):
                    continue
                for column in required:
                    if column not in record:
                        raise ValueError(f"Missing stock field: {column}")
                raw_item = str(record.get("item") or "")
                item_key = self.register_display_name(raw_item)
                display_item = self.get_display_name(item_key)
                try:
                    opening_val = record.get("opening")
                    physical_val = record.get("physical")
                    raw_unit = str(record.get("unit") or "").strip().upper()
                    if not item_key:
                        raise ValueError("Missing item name")
                    if (
                        opening_val is None or str(opening_val).strip() == ""
                        or physical_val is None or str(physical_val).strip() == ""
                    ):
                        raise ValueError("Missing stock quantity")
                    if isinstance(opening_val, bool) or isinstance(physical_val, bool):
                        raise ValueError("Stock quantity must be numeric")
                    opening = float(opening_val)
                    physical = float(physical_val)
                    if not math.isfinite(opening) or not math.isfinite(physical):
                        raise ValueError("Stock must be finite")
                    if opening < 0 or physical < 0:
                        raise ValueError("Stock cannot be negative")
                    if item_key in self.stock:
                        raise ValueError("Duplicate inventory item")
                    self.stock[item_key] = {
                        "opening": opening, "physical": physical, "raw_unit": raw_unit
                    }
                except (ValueError, TypeError) as error:
                    self.add_issue(
                        "INVALID STOCK RECORD", display_item if item_key else "Unknown",
                        severity="HIGH", reason=f"Record #{index}: {error}",
                        action="Verify physical stock details."
                    )
        except FileNotFoundError:
            raise FileNotFoundError("physical_stock.json not found")
        except json.JSONDecodeError as error:
            raise ValueError(f"Invalid JSON in physical_stock.json: {error}")
        logging.info("Physical stock loaded.")

    def detect_unit_mismatch(self):
        for transaction in self.transactions:
            item = transaction["item"]
            display_item = self.get_display_name(item)
            if item not in self.stock:
                continue
            tx_unit = transaction["raw_unit"]
            stock_unit = self.stock[item]["raw_unit"]
            if not tx_unit or not stock_unit or tx_unit == stock_unit:
                continue
            _, _, tx_dim, tx_known = self.convert_to_base_unit(1.0, tx_unit)
            _, _, stock_dim, stock_known = self.convert_to_base_unit(1.0, stock_unit)
            if tx_known and stock_known and tx_dim == stock_dim:
                self.add_issue(
                    "UNIT CONVERSION APPLIED", display_item, severity="LOW",
                    reason=(
                        f"Converted transaction unit '{tx_unit}' to match "
                        f"stock unit '{stock_unit}' ({tx_dim.lower()})."
                    ),
                    action="Confirm unit scale is intentional across recipes and deliveries."
                )
            else:
                self.incompatible_items.add(item)
                self.add_issue(
                    "UNIT MISMATCH", display_item, severity="HIGH",
                    reason=(
                        f"Incompatible units — Transaction unit: {tx_unit}, "
                        f"Stock unit: {stock_unit}."
                    ),
                    action="Correct or convert measurement units before trusting stock math."
                )

    def calculate_expected_stock(self):
        self.expected = {}
        for item, info in self.stock.items():
            opening_base, _, _, _ = self.convert_to_base_unit(info["opening"], info["raw_unit"])
            self.expected[item] = opening_base
        for transaction in self.transactions:
            item = transaction["item"]
            if item in self.incompatible_items:
                continue
            quantity = transaction["quantity"]
            ttype = transaction["type"]

            if quantity < 0:
                self.add_issue(
                    "INVALID TRANSACTION",
                    self.get_display_name(item),
                    severity="HIGH",
                    reason="Transaction quantity cannot be negative.",
                    action="Correct the transaction quantity in the source data."
                )
                continue
            stock_unit = self.stock.get(item, {}).get("raw_unit", "")
            tx_unit = transaction["raw_unit"] or stock_unit
            converted_qty, _, _, _ = self.convert_to_base_unit(quantity, tx_unit)
            if item not in self.expected:
                self.expected[item] = 0.0
            if ttype in ["PURCHASE", "RETURN_IN", "ADJUSTMENT_IN"]:
                self.expected[item] += converted_qty
            elif ttype in [
                "CONSUMPTION", "WASTAGE", "RETURN_OUT",
                "DAMAGE", "EXPIRED", "THEFT", "ADJUSTMENT_OUT"
            ]:
                self.expected[item] -= converted_qty
        logging.info("Stock validation: expected stock calculated.")

    
    def detect_negative_stock(self):
        negative_count = 0

        for item, exp_val in self.expected.items():

            # Validate expected stock values
            if not isinstance(exp_val, (int, float)) or not math.isfinite(exp_val):
                self.add_issue(
                    "INVALID EXPECTED STOCK",
                    self.get_display_name(item),
                    expected=str(exp_val),
                    severity="HIGH",
                    reason="Expected stock contains an invalid numeric value.",
                    action="Check transaction records and stock calculations."
                )
                continue

            # Check for negative stock
            if exp_val < -self.FLOAT_TOLERANCE:
                negative_count += 1

                self.add_issue(
                    "NEGATIVE EXPECTED STOCK",
                    self.get_display_name(item),
                    expected=round(exp_val, 4),
                    severity="HIGH",
                    reason="Outgoing transactions exceed available stock.",
                    action="Verify opening stock and outgoing records."
                )

                logging.warning(
                    "Negative stock reported for %s: %s",
                    self.get_display_name(item),
                    round(exp_val, 4)
                )

        logging.info(
            "Negative stock reporting completed. Total issues: %d",
            negative_count
        )


    def analyze_stock(self):
        all_items = self.get_unique_items(list(self.expected.keys()), list(self.stock.keys()))
        loss_counter = 0
        for item in all_items:
            if item in self.incompatible_items:
                continue
            display_item = self.get_display_name(item)
            expected = self.expected.get(item, 0.0)
            stock_info = self.stock.get(item)
            if stock_info is not None:
                physical, _, _, _ = self.convert_to_base_unit(
                    stock_info["physical"], stock_info["raw_unit"]
                )
            else:
                physical = 0.0
            difference = physical - expected
            if abs(difference) < self.FLOAT_TOLERANCE:
                continue
            if expected < -self.FLOAT_TOLERANCE:
                issue = "NEGATIVE STOCK MISMATCH"
                severity = "HIGH"
                reason = "Outgoing transactions exceed available stock."
                action = "Audit opening stock and outgoing transactions."
            elif difference < 0:
                shortage = abs(difference)
                exp_r = round(expected, 4)
                phys_r = round(physical, 4)
                short_r = round(shortage, 4)
                issue = (
                    "OUT OF STOCK / POSSIBLE LOSS"
                    if physical == 0 and expected > self.FLOAT_TOLERANCE
                    else "POSSIBLE STOCK LOSS / THEFT"
                )
                severity = "HIGH" if shortage > max(expected, 0.0) * 0.25 else "MEDIUM"
                idx = loss_counter
                loss_counter += 1
                reason = self.LOSS_REASONS[idx % len(self.LOSS_REASONS)].format(
                    physical=phys_r, expected=exp_r, shortage=short_r
                )
                action = self.LOSS_ACTIONS[idx % len(self.LOSS_ACTIONS)]
            else:
                issue = "STOCK SURPLUS"
                severity = "MEDIUM"
                reason = (
                    f"Physical stock ({round(physical, 4)}) is higher than "
                    f"expected stock ({round(expected, 4)}) by {round(difference, 4)}. "
                    "Possible causes include missing purchase entries or unrecorded returns."
                )
                action = "Check supplier invoices, delivery receipts, and return records."
            self.add_issue(
                issue, display_item, round(expected, 4), round(physical, 4),
                round(difference, 4), severity, reason, action
            )

    def detect_unknown_items(self):
        for transaction in self.transactions:
            item = transaction["item"]
            if item not in self.stock:
                self.add_issue(
                    "UNKNOWN TRANSACTION ITEM", self.get_display_name(item),
                    severity="MEDIUM",
                    reason="Item is not registered in physical stock.",
                    action="Verify and register the inventory item."
                )
        no_history_counter = 0
        for item in self.stock:
            found = False
            for transaction in self.transactions:
                if transaction["item"] == item:
                    found = True
                    break
            if not found:
                idx = no_history_counter
                no_history_counter += 1
                self.add_issue(
                    "NO TRANSACTION HISTORY", self.get_display_name(item),
                    severity="LOW",
                    reason=self.NO_HISTORY_REASONS[idx % len(self.NO_HISTORY_REASONS)],
                    action=self.NO_HISTORY_ACTIONS[idx % len(self.NO_HISTORY_ACTIONS)]
                )

    def detect_unusual_consumption(self):
        consumption_entries = {}
        for transaction in self.transactions:
            if transaction["type"] != "CONSUMPTION":
                continue
            item = transaction["item"]
            if item in self.incompatible_items:
                continue
            stock_unit = self.stock.get(item, {}).get("raw_unit", "")
            tx_unit = transaction["raw_unit"] or stock_unit
            converted_qty, _, _, _ = self.convert_to_base_unit(transaction["quantity"], tx_unit)
            consumption_entries.setdefault(item, []).append({
                "quantity": converted_qty,
                "parsed_dt": transaction["parsed_dt"],
                "row_number": transaction["row_number"],
                "date_label": transaction["date"] or transaction["raw_date"] or "undated"
            })
        for item, entries in consumption_entries.items():
            if len(entries) < 3:
                continue
            ordered_entries = sorted(
                entries,
                key=lambda e: (e["parsed_dt"] is None, e["parsed_dt"] or datetime.max, e["row_number"])
            )
            quantities = [e["quantity"] for e in ordered_entries]
            sorted_values = []
            for value in quantities:
                position = 0
                while position < len(sorted_values) and sorted_values[position] <= value:
                    position += 1
                sorted_values.insert(position, value)
            count = len(sorted_values)
            middle = count // 2
            median = (
                (sorted_values[middle - 1] + sorted_values[middle]) / 2.0
                if count % 2 == 0 else sorted_values[middle]
            )
            if median <= self.FLOAT_TOLERANCE:
                threshold = self.MIN_CONSUMPTION_SPIKE
                baseline_desc = f"historical median is 0.00; using minimum spike threshold {threshold:.2f}"
            else:
                threshold = max(median * 2.0, self.MIN_CONSUMPTION_SPIKE)
                baseline_desc = f"twice the historical median {median:.2f} (threshold {threshold:.2f})"
            for entry in ordered_entries:
                qty = entry["quantity"]
                if qty > threshold + self.FLOAT_TOLERANCE:
                    self.add_issue(
                        "UNUSUAL CONSUMPTION", self.get_display_name(item), severity="HIGH",
                        reason=(
                            f"Consumption {qty:.2f} on {entry['date_label']} "
                            f"(record #{entry['row_number']}) exceeds {baseline_desc}."
                        ),
                        action="Inspect kitchen usage, portion sizes, and wastage records."
                    )

    def detect_wastage_patterns(self):
        wastage, damage, expiry, theft = {}, {}, {}, {}
        for transaction in self.transactions:
            item = transaction["item"]
            ttype = transaction["type"]
            if item in self.incompatible_items:
                continue
            stock_unit = self.stock.get(item, {}).get("raw_unit", "")
            tx_unit = transaction["raw_unit"] or stock_unit
            converted_qty, _, _, _ = self.convert_to_base_unit(transaction["quantity"], tx_unit)
            if ttype == "WASTAGE":
                wastage[item] = wastage.get(item, 0.0) + converted_qty
            elif ttype == "DAMAGE":
                damage[item] = damage.get(item, 0.0) + converted_qty
            elif ttype == "EXPIRED":
                expiry[item] = expiry.get(item, 0.0) + converted_qty
            elif ttype == "THEFT":
                theft[item] = theft.get(item, 0.0) + converted_qty
        categories = [
            ("RECORDED WASTAGE", wastage, self.WASTAGE_TEMPLATES),
            ("DAMAGED STOCK", damage, self.DAMAGE_TEMPLATES),
            ("EXPIRED STOCK", expiry, self.EXPIRY_TEMPLATES),
            ("RECORDED THEFT", theft, self.THEFT_TEMPLATES),
        ]
        for issue, records, templates in categories:
            item_index = 0
            for item, total_qty in records.items():
                if total_qty > self.FLOAT_TOLERANCE:
                    reason_tpl, action_tpl = templates[item_index % len(templates)]
                    item_index += 1
                    self.add_issue(
                        issue, self.get_display_name(item), severity="MEDIUM",
                        reason=reason_tpl.format(qty=round(total_qty, 4)),
                        action=action_tpl
                    )

    def build_report_lines(self):
        lines = [
            "",
            "=" * 70,
            "       QSR INVENTORY AUDIT AND ANOMALY REPORT",
            "=" * 70,
            f"Report Generated At: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        ]

        if not self.report:
            lines.append("\nNo discrepancies found!")

        for number, record in enumerate(self.report, start=1):
            lines.append(f"\nIssue Number: {number}")
            lines.append("-" * 55)
            lines.append(f"Issue: {record['Issue']}")
            lines.append(f"Item: {record['Item']}")
            lines.append(f"Severity: {record['Severity']}")

            if record["Expected Stock"] != "":
                lines.append(f"Expected Stock: {record['Expected Stock']}")
                lines.append(f"Physical Stock: {record['Physical Stock']}")
                lines.append(f"Difference: {record['Difference']}")

            lines.append(f"Possible Reason: {record['Possible Reason']}")
            lines.append(f"Recommended Action: {record['Recommended Action']}")

        lines.extend([
            "", "=" * 70, "                 AUDIT SUMMARY", "=" * 70,
            f"Total Issues: {len(self.report)}",
            f"HIGH Severity: {self.severity_count['HIGH']}",
            f"MEDIUM Severity: {self.severity_count['MEDIUM']}",
            f"LOW Severity: {self.severity_count['LOW']}", "=" * 70
        ])

        return lines
    def build_report_payload(self):
        issues_with_numbers = []
        for number, record in enumerate(self.report, start=1):
            entry = {"Issue Number": number}
            entry.update(record)
            issues_with_numbers.append(entry)
        return {
            "report_title": "QSR INVENTORY AUDIT AND ANOMALY REPORT",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "summary": {
                "Total Issues": len(self.report),
                "HIGH Severity": self.severity_count["HIGH"],
                "MEDIUM Severity": self.severity_count["MEDIUM"],
                "LOW Severity": self.severity_count["LOW"]
            },
            "issues": issues_with_numbers
        }

    def generate_report(self):
        payload = self.build_report_payload()
        with open("mismatch_report.json", "w", encoding="utf-8", newline="\n") as file:
            json.dump(payload, file, indent=2)
        logging.info("Mismatch report generated as JSON.")
        print("\nReport saved as mismatch_report.json")

    def display_report(self):
        print("\n".join(self.build_report_lines()))

    def run_audit(self):
        try:
            logging.info("Inventory audit started.")
            print("\nReading transaction records...")
            self.read_transactions()
            print("Reading physical stock records...")
            self.read_stock()
            print("Checking measurement units...")
            self.detect_unit_mismatch()
            print("Calculating expected stock...")
            self.calculate_expected_stock()
            print("Checking negative stock...")
            self.detect_negative_stock()
            print("Analyzing stock mismatches...")
            self.analyze_stock()
            print("Checking unknown inventory items...")
            self.detect_unknown_items()
            print("Detecting unusual consumption...")
            self.detect_unusual_consumption()
            print("Checking wastage, damage, expiry and theft...")
            self.detect_wastage_patterns()
            print("Displaying detailed report...")
            self.display_report()
            print("Generating JSON report...")
            self.generate_report()
            logging.info("Inventory audit completed.")
        except FileNotFoundError as error:
            print("\nFile Error:", error)
            logging.error(str(error))
        except PermissionError:
            print("\nPermission Error: Close report/JSON files and try again.")
            logging.error("Permission denied.")
        except (ValueError, OSError) as error:
            print("\nProcessing Error:", error)
            logging.exception("Inventory audit failed.")


if __name__ == "__main__":
    audit = InventoryAudit()
    audit.run_audit()
    