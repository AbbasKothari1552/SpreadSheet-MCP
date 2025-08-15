import os
import sys
import traceback
from typing import List, Dict, Any, Optional, Union

from fastmcp import FastMCP
import gspread
from google.oauth2.service_account import Credentials
from dotenv import load_dotenv

load_dotenv()

# --- Config ---
SCOPES = [
    'https://www.googleapis.com/auth/spreadsheets',
    'https://www.googleapis.com/auth/drive'
]
SERVICE_ACCOUNT_PATH = os.getenv("SERVICE_ACCOUNT_PATH", "service_account.json")
SPREADSHEET_ID = os.getenv("SPREADSHEET_ID")

print("🔹 SERVICE_ACCOUNT_PATH:", SERVICE_ACCOUNT_PATH)
print("🔹 SPREADSHEET_ID:", SPREADSHEET_ID)

if not SPREADSHEET_ID:
    print("⚠️ WARNING: SPREADSHEET_ID environment variable is not set.")

# --- Setup MCP Server ---
app = FastMCP("gspread Spreadsheet MCP")

# --- Global Variables ---
gc = None  # gspread client
spreadsheet = None

# --- Initialize gspread ---
def init_gspread():
    global gc, spreadsheet
    try:
        if not os.path.exists(SERVICE_ACCOUNT_PATH):
            raise FileNotFoundError(f"Service account file not found: {SERVICE_ACCOUNT_PATH}")

        # Initialize credentials and gspread client
        creds = Credentials.from_service_account_file(SERVICE_ACCOUNT_PATH, scopes=SCOPES)
        gc = gspread.authorize(creds)
        spreadsheet = gc.open_by_key(SPREADSHEET_ID)
        
        print(f"✅ gspread initialized. Connected to: {spreadsheet.title}")
        return True
    except Exception as e:
        print("❌ ERROR initializing gspread:", e)
        traceback.print_exc()
        return False

# Initialize immediately
if not init_gspread():
    sys.exit(1)

# --- MCP Tools ---
@app.tool()
def list_sheets() -> List[str]:
    """List all sheets in the spreadsheet"""
    try:
        if not spreadsheet:
            return []
        return [worksheet.title for worksheet in spreadsheet.worksheets()]
    except Exception as e:
        print(f"❌ Error listing sheets: {e}")
        return []

@app.tool()
def get_sheet_info(sheet_name: str) -> dict:
    """Get information about a specific sheet"""
    try:
        if not spreadsheet:
            return {"status": "error", "error": "Spreadsheet not initialized"}
            
        try:
            worksheet = spreadsheet.worksheet(sheet_name)
        except gspread.WorksheetNotFound:
            return {"status": "error", "error": f"Sheet '{sheet_name}' not found"}
        
        data = worksheet.get_all_values()
        
        # Get basic info
        row_count = len(data)
        col_count = len(data[0]) if data else 0
        
        # Get headers (first row)
        try:
            headers = worksheet.row_values(1) if row_count > 0 else []
        except:
            headers = []
        
        # Get sample data (first 2 data rows)
        sample_data = []
        try:
            if row_count > 1:
                sample_data = [worksheet.row_values(i) for i in range(2, min(4, row_count + 1))]
        except:
            pass
        
        return {
            "status": "success",
            "sheet_name": sheet_name,
            "headers": headers,
            "row_count": row_count,
            "column_count": col_count,
            "sample_data": sample_data
        }
    except Exception as e:
        print(f"❌ Error getting sheet info: {e}")
        return {"status": "error", "sheet_name": sheet_name, "error": str(e)}

@app.tool()
def create_sheet(sheet_name: str) -> dict:
    """Create a new sheet"""
    try:
        if not spreadsheet:
            return {"status": "error", "error": "Spreadsheet not initialized"}
            
        # Check if sheet already exists
        existing_sheets = list_sheets()
        if sheet_name in existing_sheets:
            return {"status": "exists", "sheet_name": sheet_name, "message": f"Sheet '{sheet_name}' already exists"}
        
        # Create new worksheet
        worksheet = spreadsheet.add_worksheet(title=sheet_name, rows=1000, cols=26)
        
        return {
            "status": "created",
            "sheet_name": sheet_name,
            "sheet_id": worksheet.id,
            "message": f"Sheet '{sheet_name}' created successfully"
        }
    except Exception as e:
        print(f"❌ Error creating sheet: {e}")
        return {"status": "error", "sheet_name": sheet_name, "error": str(e)}

@app.tool()
def create_sheet_with_headers(sheet_name: str, headers: List[str]) -> dict:
    """Create a new sheet with headers"""
    try:
        if not spreadsheet:
            return {"status": "error", "error": "Spreadsheet not initialized"}
            
        # Create sheet first
        create_result = create_sheet(sheet_name)
        if create_result["status"] == "error":
            return create_result
        if create_result["status"] == "exists":
            return create_result
        
        # Add headers
        if headers:
            worksheet = spreadsheet.worksheet(sheet_name)
            worksheet.update('A1', [headers])
            
        return {
            "status": "created_with_headers",
            "sheet_name": sheet_name,
            "headers": headers,
            "message": f"Sheet '{sheet_name}' created with {len(headers)} headers"
        }
    except Exception as e:
        print(f"❌ Error creating sheet with headers: {e}")
        return {"status": "error", "sheet_name": sheet_name, "error": str(e)}

@app.tool()
def append_rows(sheet_name: str, rows: List[List[str]]) -> dict:
    """Append rows to a sheet"""
    try:
        if not spreadsheet:
            return {"status": "error", "error": "Spreadsheet not initialized"}
            
        if not rows:
            return {"status": "error", "error": "No rows provided"}
        
        try:
            worksheet = spreadsheet.worksheet(sheet_name)
        except gspread.WorksheetNotFound:
            return {"status": "error", "error": f"Sheet '{sheet_name}' not found"}
        
        # Append rows
        worksheet.append_rows(rows)
        
        return {
            "status": "success",
            "updatedRows": len(rows),
            "message": f"Successfully appended {len(rows)} rows to {sheet_name}"
        }
    except Exception as e:
        print(f"❌ Error appending rows: {e}")
        return {"status": "error", "sheet_name": sheet_name, "error": str(e)}

@app.tool()
def append_structured_data(sheet_name: str, data: List[Dict[str, Any]]) -> dict:
    """
    Append structured data (list of dictionaries) to a sheet with automatic column mapping.
    The function will automatically map data keys to sheet column headers.
    """
    try:
        if not spreadsheet:
            return {"status": "error", "error": "Spreadsheet not initialized"}
            
        if not data:
            return {"status": "error", "error": "No data provided"}
        
        if not isinstance(data[0], dict):
            return {"status": "error", "error": "Data must be a list of dictionaries"}
        
        try:
            worksheet = spreadsheet.worksheet(sheet_name)
            # Get headers easily
            try:
                headers = worksheet.row_values(1) if worksheet.row_count > 0 else []
            except:
                headers = []
        except gspread.WorksheetNotFound:
            # Create sheet with headers from data
            headers = list(data[0].keys())
            create_result = create_sheet_with_headers(sheet_name, headers)
            if create_result["status"] == "error":
                return create_result
            worksheet = spreadsheet.worksheet(sheet_name)
        
        # Auto-generate column mapping
        column_mapping = {}
        data_keys = list(data[0].keys())
        for key in data_keys:
            if key in headers:
                column_mapping[key] = key
            else:
                # Case-insensitive match
                for header in headers:
                    if key.lower() == header.lower():
                        column_mapping[key] = header
                        break
        
        # Convert data to rows
        rows = []
        for record in data:
            row = [""] * len(headers)
            for data_key, sheet_column in column_mapping.items():
                if sheet_column in headers and data_key in record:
                    col_index = headers.index(sheet_column)
                    row[col_index] = str(record[data_key])
            rows.append(row)
        
        # Append rows
        worksheet.append_rows(rows)
        
        return {
            "status": "success",
            "updatedRows": len(rows),
            "column_mapping_used": column_mapping,
            "headers_found": headers,
            "message": f"Successfully appended {len(rows)} structured records to {sheet_name}"
        }
        
    except Exception as e:
        print(f"❌ Error appending structured data: {e}")
        return {"status": "error", "sheet_name": sheet_name, "error": str(e)}

@app.tool()
def append_structured_data_with_mapping(sheet_name: str, data: List[Dict[str, Any]], column_mapping: Dict[str, str]) -> dict:
    """
    Append structured data with explicit column mapping.
    
    Args:
        sheet_name: Name of the target sheet
        data: List of dictionaries containing the data
        column_mapping: Mapping of data keys to sheet column headers
                       Format: {"data_key": "sheet_column_header"}
    """
    try:
        if not spreadsheet:
            return {"status": "error", "error": "Spreadsheet not initialized"}
            
        if not data:
            return {"status": "error", "error": "No data provided"}
        
        if not isinstance(data[0], dict):
            return {"status": "error", "error": "Data must be a list of dictionaries"}
        
        try:
            worksheet = spreadsheet.worksheet(sheet_name)
            headers = worksheet.row_values(1) if worksheet.row_count > 0 else []
        except gspread.WorksheetNotFound:
            return {"status": "error", "error": f"Sheet '{sheet_name}' not found"}
        
        if not headers:
            return {"status": "error", "error": f"Sheet '{sheet_name}' has no headers"}
        
        # Convert data to rows based on explicit mapping
        rows = []
        for record in data:
            row = [""] * len(headers)
            for data_key, sheet_column in column_mapping.items():
                if sheet_column in headers and data_key in record:
                    col_index = headers.index(sheet_column)
                    row[col_index] = str(record[data_key])
            rows.append(row)
        
        # Append rows
        worksheet.append_rows(rows)
        
        return {
            "status": "success",
            "updatedRows": len(rows),
            "column_mapping_used": column_mapping,
            "message": f"Successfully appended {len(rows)} records with custom mapping to {sheet_name}"
        }
        
    except Exception as e:
        print(f"❌ Error appending with mapping: {e}")
        return {"status": "error", "sheet_name": sheet_name, "error": str(e)}

@app.tool()
def update_cells(sheet_name: str, range_name: str, values: List[List[str]]) -> dict:
    """Update specific cells in a sheet"""
    try:
        if not spreadsheet:
            return {"status": "error", "error": "Spreadsheet not initialized"}
            
        try:
            worksheet = spreadsheet.worksheet(sheet_name)
        except gspread.WorksheetNotFound:
            return {"status": "error", "error": f"Sheet '{sheet_name}' not found"}
        
        # Update range
        worksheet.update(range_name, values)
        
        return {
            "status": "success",
            "range": range_name,
            "message": f"Successfully updated range {range_name} in {sheet_name}"
        }
    except Exception as e:
        print(f"❌ Error updating cells: {e}")
        return {"status": "error", "sheet_name": sheet_name, "error": str(e)}

@app.tool()
def read_sheet(sheet_name: str, range_name: str = None) -> dict:
    """Read data from a sheet"""
    try:
        if not spreadsheet:
            return {"status": "error", "error": "Spreadsheet not initialized"}
            
        try:
            worksheet = spreadsheet.worksheet(sheet_name)
        except gspread.WorksheetNotFound:
            return {"status": "error", "error": f"Sheet '{sheet_name}' not found"}
        
        if range_name:
            # Read specific range
            values = worksheet.get(range_name)
        else:
            # Read all data
            values = worksheet.get_all_values()
        
        return {
            "status": "success",
            "range": range_name or "All data",
            "values": values,
            "row_count": len(values)
        }
    except Exception as e:
        print(f"❌ Error reading sheet: {e}")
        return {"status": "error", "sheet_name": sheet_name, "error": str(e)}

@app.tool()
def get_records_as_dicts(sheet_name: str) -> dict:
    """Get all records as list of dictionaries (headers as keys)"""
    try:
        if not spreadsheet:
            return {"status": "error", "error": "Spreadsheet not initialized"}
            
        try:
            worksheet = spreadsheet.worksheet(sheet_name)
        except gspread.WorksheetNotFound:
            return {"status": "error", "error": f"Sheet '{sheet_name}' not found"}
        
        # Get records as dictionaries
        records = worksheet.get_all_records()
        
        return {
            "status": "success",
            "records": records,
            "count": len(records),
            "message": f"Retrieved {len(records)} records from {sheet_name}"
        }
    except Exception as e:
        print(f"❌ Error getting records: {e}")
        return {"status": "error", "sheet_name": sheet_name, "error": str(e)}

# --- Run Server ---
if __name__ == "__main__":
    print("🚀 Starting gspread MCP Server on http://127.0.0.1:8001/mcp ...")
    try:
        app.run(
            transport="http",
            host="127.0.0.1",
            port=8001,
            log_level="debug",
        )
    except Exception as e:
        print("❌ MCP Server failed to start:", e)
        traceback.print_exc()
        sys.exit(1)