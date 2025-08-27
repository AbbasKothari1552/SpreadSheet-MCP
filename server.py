import os
import sys
import traceback
import json
import pickle
from typing import List, Dict, Any, Optional, Union
from pathlib import Path

from fastmcp import FastMCP
import gspread
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from dotenv import load_dotenv

load_dotenv()

# --- OAuth Config ---
SCOPES = [
    'https://www.googleapis.com/auth/spreadsheets',
    'https://www.googleapis.com/auth/drive'
]

# OAuth credentials file (download from Google Cloud Console)
CREDENTIALS_FILE = os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json")
TOKEN_FILE = os.getenv("TOKEN_FILE", "token.pickle")

# Default folder for operations
DRIVE_FOLDER_ID = os.getenv("DRIVE_FOLDER_ID")

print(" OAuth Credentials File:", CREDENTIALS_FILE)
print(" Token File:", TOKEN_FILE)
print(" Default Folder ID:", DRIVE_FOLDER_ID)

# --- Setup MCP Server ---
app = FastMCP("Google Sheets OAuth MCP Server")

# --- Global Variables ---
gc = None  # gspread client
drive_service = None  # Google Drive API service
sheets_service = None  # Google Sheets API service
current_spreadsheet = None  # Currently active spreadsheet
current_user_email = None  # Current authenticated user
creds = None  # OAuth credentials

# --- OAuth Authentication ---
def authenticate_user():
    """Authenticate user using OAuth 2.0"""
    global gc, drive_service, sheets_service, current_user_email, creds
    
    creds = None
    token_path = Path(TOKEN_FILE)
    
    # Load existing token if available
    if token_path.exists():
        try:
            with open(token_path, 'rb') as token:
                creds = pickle.load(token)
                print(" Loaded existing OAuth token")
        except Exception as e:
            print(f" Error loading token: {e}")
            creds = None
    
    # If no valid credentials, run OAuth flow
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                print(" Refreshing expired token...")
                creds.refresh(Request())
                print(" Token refreshed successfully")
            except Exception as e:
                print(f" Error refreshing token: {e}")
                creds = None
        
        if not creds:
            if not os.path.exists(CREDENTIALS_FILE):
                raise FileNotFoundError(f"OAuth credentials file not found: {CREDENTIALS_FILE}")
            
            print(" Starting OAuth flow...")
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            
            # Run local server for OAuth callback
            creds = flow.run_local_server(port=0, open_browser=True)
            print("OAuth authentication completed")
        
        # Save token for future use
        try:
            with open(token_path, 'wb') as token:
                pickle.dump(creds, token)
                print(f" Token saved to {token_path}")
        except Exception as e:
            print(f" Could not save token: {e}")
    
    # Initialize services
    try:
        # Initialize gspread
        gc = gspread.authorize(creds)
        
        # Initialize Google APIs
        drive_service = build('drive', 'v3', credentials=creds)
        sheets_service = build('sheets', 'v4', credentials=creds)
        
        # Get user info
        try:
            about = drive_service.about().get(fields="user").execute()
            current_user_email = about.get('user', {}).get('emailAddress', 'Unknown')
            print(f"👤 Authenticated as: {current_user_email}")
        except:
            current_user_email = "Unknown"
        
        print(" All services initialized successfully")
        return True
        
    except Exception as e:
        print(f" Error initializing services: {e}")
        traceback.print_exc()
        return False

def ensure_authenticated():
    """Ensure user is authenticated, return error dict if not"""
    if not gc or not creds or not creds.valid:
        return {"status": "error", "error": "User not authenticated. Please run authentication first."}
    return None

# --- Authentication Tools ---
@app.tool()
def authenticate() -> dict:
    """Authenticate with Google using OAuth 2.0"""
    try:
        success = authenticate_user()
        if success:
            return {
                "status": "authenticated",
                "user_email": current_user_email,
                "message": f"Successfully authenticated as {current_user_email}"
            }
        else:
            return {"status": "error", "error": "Authentication failed"}
    except Exception as e:
        return {"status": "error", "error": str(e)}

@app.tool()
def get_auth_status() -> dict:
    """Get current authentication status"""
    try:
        if not creds:
            return {"status": "not_authenticated", "message": "No authentication credentials found"}
        
        if not creds.valid:
            return {"status": "expired", "message": "Authentication credentials have expired"}
        
        return {
            "status": "authenticated",
            "user_email": current_user_email,
            "token_expires": creds.expiry.isoformat() if creds.expiry else "Unknown",
            "scopes": creds.scopes if hasattr(creds, 'scopes') else SCOPES,
            "message": f"Authenticated as {current_user_email}"
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}

@app.tool()
def revoke_authentication() -> dict:
    """Revoke current authentication and remove stored tokens"""
    global gc, drive_service, sheets_service, current_user_email, creds, current_spreadsheet
    
    try:
        # Revoke the token
        if creds and creds.valid:
            try:
                creds.revoke(Request())
                print(" OAuth token revoked")
            except:
                pass
        
        # Clear variables
        gc = None
        drive_service = None
        sheets_service = None
        current_user_email = None
        creds = None
        current_spreadsheet = None
        
        # Remove token file
        token_path = Path(TOKEN_FILE)
        if token_path.exists():
            token_path.unlink()
            print(" Token file removed")
        
        return {
            "status": "revoked",
            "message": "Authentication revoked successfully"
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}

# --- Helper Functions ---
def get_spreadsheet_by_id(spreadsheet_id: str = None):
    """Get spreadsheet by ID, fallback to current if not provided"""
    try:
        if spreadsheet_id:
            return gc.open_by_key(spreadsheet_id)
        elif current_spreadsheet:
            return current_spreadsheet
        else:
            return None
    except Exception as e:
        print(f" Error getting spreadsheet: {e}")
        return None

def move_file_to_folder(file_id: str, folder_id: str = None):
    """Move a file to a specific Drive folder"""
    try:
        if not folder_id:
            folder_id = DRIVE_FOLDER_ID
            
        if not folder_id:
            return True  # No folder specified, file stays in root
            
        # Get current parents
        file = drive_service.files().get(fileId=file_id, fields='parents').execute()
        previous_parents = ",".join(file.get('parents'))
        
        # Move file
        drive_service.files().update(
            fileId=file_id,
            addParents=folder_id,
            removeParents=previous_parents,
            fields='id, parents'
        ).execute()
        
        return True
    except Exception as e:
        print(f" Warning: Could not move file to folder: {e}")
        return False

# --- Spreadsheet Management Tools ---
@app.tool()
def create_spreadsheet(title: str, folder_id: str = None) -> dict:
    """Create a new Google Spreadsheet"""
    auth_error = ensure_authenticated()
    if auth_error:
        return auth_error
    
    try:
        # Create new spreadsheet
        new_spreadsheet = gc.create(title)
        
        # Move to specified folder
        target_folder = folder_id or DRIVE_FOLDER_ID
        if target_folder:
            move_file_to_folder(new_spreadsheet.id, target_folder)
        
        return {
            "status": "created",
            "spreadsheet_id": new_spreadsheet.id,
            "spreadsheet_url": new_spreadsheet.url,
            "title": new_spreadsheet.title,
            "folder_id": target_folder,
            "created_by": current_user_email,
            "message": f"Spreadsheet '{title}' created successfully"
        }
        
    except Exception as e:
        return {"status": "error", "error": str(e)}

@app.tool()
def list_spreadsheets(folder_id: str = None, limit: int = 20) -> dict:
    """List spreadsheets in a Drive folder"""
    auth_error = ensure_authenticated()
    if auth_error:
        return auth_error
    
    try:
        target_folder = folder_id or DRIVE_FOLDER_ID
        
        # Build query
        if target_folder:
            query = f"'{target_folder}' in parents and mimeType='application/vnd.google-apps.spreadsheet' and trashed=false"
        else:
            query = "mimeType='application/vnd.google-apps.spreadsheet' and trashed=false"
        
        # Get spreadsheets
        results = drive_service.files().list(
            q=query,
            pageSize=limit,
            fields="files(id, name, webViewLink, createdTime, modifiedTime, owners)"
        ).execute()
        
        files = results.get('files', [])
        
        spreadsheets = []
        for file in files:
            owners = file.get('owners', [{}])
            owner_email = owners[0].get('emailAddress', 'Unknown') if owners else 'Unknown'
            
            spreadsheets.append({
                "id": file.get("id"),
                "name": file.get("name"),
                "url": file.get("webViewLink"),
                "created": file.get("createdTime"),
                "modified": file.get("modifiedTime"),
                "owner": owner_email
            })
        
        return {
            "status": "success",
            "spreadsheets": spreadsheets,
            "count": len(spreadsheets),
            "folder_id": target_folder,
            "user": current_user_email,
            "message": f"Found {len(spreadsheets)} spreadsheets"
        }
        
    except Exception as e:
        return {"status": "error", "error": str(e)}

@app.tool()
def switch_spreadsheet(spreadsheet_id: str) -> dict:
    """Switch to a different spreadsheet as the default"""
    auth_error = ensure_authenticated()
    if auth_error:
        return auth_error
    
    global current_spreadsheet
    try:
        new_spreadsheet = gc.open_by_key(spreadsheet_id)
        current_spreadsheet = new_spreadsheet
        
        return {
            "status": "switched",
            "spreadsheet_id": spreadsheet_id,
            "title": new_spreadsheet.title,
            "url": new_spreadsheet.url,
            "user": current_user_email,
            "message": f"Switched to spreadsheet: {new_spreadsheet.title}"
        }
        
    except Exception as e:
        return {"status": "error", "error": str(e)}

@app.tool()
def get_current_spreadsheet() -> dict:
    """Get information about the currently active spreadsheet"""
    auth_error = ensure_authenticated()
    if auth_error:
        return auth_error
    
    try:
        if not current_spreadsheet:
            return {"status": "none", "message": "No spreadsheet currently active"}
        
        return {
            "status": "active",
            "spreadsheet_id": current_spreadsheet.id,
            "title": current_spreadsheet.title,
            "url": current_spreadsheet.url,
            "sheet_count": len(current_spreadsheet.worksheets()),
            "user": current_user_email,
            "message": f"Currently using: {current_spreadsheet.title}"
        }
        
    except Exception as e:
        return {"status": "error", "error": str(e)}

# --- Worksheet Management ---
@app.tool()
def list_sheets(spreadsheet_id: str = None) -> dict:
    """List all sheets in the spreadsheet"""
    auth_error = ensure_authenticated()
    if auth_error:
        return auth_error
    
    try:
        target_spreadsheet = get_spreadsheet_by_id(spreadsheet_id)
        if not target_spreadsheet:
            return {"status": "error", "error": "No spreadsheet available"}
        
        sheets = []
        for worksheet in target_spreadsheet.worksheets():
            sheets.append({
                "title": worksheet.title,
                "id": worksheet.id,
                "row_count": worksheet.row_count,
                "col_count": worksheet.col_count
            })
        
        return {
            "status": "success",
            "sheets": sheets,
            "count": len(sheets),
            "spreadsheet_title": target_spreadsheet.title,
            "message": f"Found {len(sheets)} sheets"
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}

def _create_sheet(sheet_name: str, spreadsheet_id: str = None, rows: int = 1000, cols: int = 26) -> dict:
    """Create a new sheet"""
    auth_error = ensure_authenticated()
    if auth_error:
        return auth_error
    
    try:
        target_spreadsheet = get_spreadsheet_by_id(spreadsheet_id)
        if not target_spreadsheet:
            return {"status": "error", "error": "No spreadsheet available"}
        
        # Check if sheet already exists
        existing_sheets = [ws.title for ws in target_spreadsheet.worksheets()]
        if sheet_name in existing_sheets:
            return {"status": "exists", "sheet_name": sheet_name, "message": f"Sheet '{sheet_name}' already exists"}
        
        # Create new worksheet
        worksheet = target_spreadsheet.add_worksheet(title=sheet_name, rows=rows, cols=cols)
        
        return {
            "status": "created",
            "sheet_name": sheet_name,
            "sheet_id": worksheet.id,
            "rows": rows,
            "cols": cols,
            "spreadsheet_title": target_spreadsheet.title,
            "message": f"Sheet '{sheet_name}' created successfully"
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}

# Register as MCP tool
@app.tool()
def create_sheet(sheet_name: str, spreadsheet_id: str = None, rows: int = 1000, cols: int = 26) -> dict:
    return _create_sheet(sheet_name, spreadsheet_id, rows, cols)

@app.tool()
def create_sheet_with_headers(sheet_name: str, headers: List[str], spreadsheet_id: str = None) -> dict:
    """Create a new sheet with headers"""
    auth_error = ensure_authenticated()
    if auth_error:
        return auth_error
    
    try:
        # Create sheet first
        create_result = _create_sheet(sheet_name, spreadsheet_id)
        if create_result["status"] in ["error", "exists"]:
            return create_result
        
        # Add headers
        target_spreadsheet = get_spreadsheet_by_id(spreadsheet_id)
        if headers and target_spreadsheet:
            worksheet = target_spreadsheet.worksheet(sheet_name)
            worksheet.update('A1', [headers])
            
        return {
            "status": "created_with_headers",
            "sheet_name": sheet_name,
            "headers": headers,
            "spreadsheet_title": target_spreadsheet.title if target_spreadsheet else "Unknown",
            "message": f"Sheet '{sheet_name}' created with {len(headers)} headers"
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}

# --- Data Operations ---
@app.tool()
def append_rows(sheet_name: str, rows: List[List[str]], spreadsheet_id: str = None) -> dict:
    """Append rows to a sheet"""
    auth_error = ensure_authenticated()
    if auth_error:
        return auth_error
    
    try:
        target_spreadsheet = get_spreadsheet_by_id(spreadsheet_id)
        if not target_spreadsheet:
            return {"status": "error", "error": "No spreadsheet available"}
            
        if not rows:
            return {"status": "error", "error": "No rows provided"}
        
        try:
            worksheet = target_spreadsheet.worksheet(sheet_name)
        except gspread.WorksheetNotFound:
            return {"status": "error", "error": f"Sheet '{sheet_name}' not found"}
        
        worksheet.append_rows(rows)
        
        return {
            "status": "success",
            "updated_rows": len(rows),
            "sheet_name": sheet_name,
            "spreadsheet_title": target_spreadsheet.title,
            "message": f"Successfully appended {len(rows)} rows to {sheet_name}"
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}

# @app.tool()
def append_structured_data(sheet_name: str, data: List[Dict[str, Any]], spreadsheet_id: str = None) -> dict:
    """Append structured data with automatic column mapping"""
    auth_error = ensure_authenticated()
    if auth_error:
        return auth_error
    
    try:
        target_spreadsheet = get_spreadsheet_by_id(spreadsheet_id)
        if not target_spreadsheet:
            return {"status": "error", "error": "No spreadsheet available"}
            
        if not data or not isinstance(data[0], dict):
            return {"status": "error", "error": "Data must be a list of dictionaries"}
        
        try:
            worksheet = target_spreadsheet.worksheet(sheet_name)
            headers = worksheet.row_values(1) if worksheet.row_count > 0 else []
        except gspread.WorksheetNotFound:
            # Create sheet with headers from data
            headers = list(data[0].keys())
            create_result = create_sheet_with_headers(sheet_name, headers, spreadsheet_id)
            if create_result["status"] == "error":
                return create_result
            worksheet = target_spreadsheet.worksheet(sheet_name)
        
        # Auto-generate column mapping
        column_mapping = {}
        for key in data[0].keys():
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
        
        worksheet.append_rows(rows)
        
        return {
            "status": "success",
            "updated_rows": len(rows),
            "column_mapping_used": column_mapping,
            "headers_found": headers,
            "sheet_name": sheet_name,
            "spreadsheet_title": target_spreadsheet.title,
            "message": f"Successfully appended {len(rows)} structured records to {sheet_name}"
        }
        
    except Exception as e:
        return {"status": "error", "error": str(e)}

@app.tool()
def read_sheet(sheet_name: str, range_name: str = None, spreadsheet_id: str = None) -> dict:
    """Read data from a sheet"""
    auth_error = ensure_authenticated()
    if auth_error:
        return auth_error
    
    try:
        target_spreadsheet = get_spreadsheet_by_id(spreadsheet_id)
        if not target_spreadsheet:
            return {"status": "error", "error": "No spreadsheet available"}
            
        try:
            worksheet = target_spreadsheet.worksheet(sheet_name)
        except gspread.WorksheetNotFound:
            return {"status": "error", "error": f"Sheet '{sheet_name}' not found"}
        
        if range_name:
            values = worksheet.get(range_name)
        else:
            values = worksheet.get_all_values()
        
        return {
            "status": "success",
            "range": range_name or "All data",
            "values": values,
            "row_count": len(values),
            "sheet_name": sheet_name,
            "spreadsheet_title": target_spreadsheet.title,
            "message": f"Retrieved {len(values)} rows from {sheet_name}"
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}

@app.tool()
def get_records_as_dicts(sheet_name: str, spreadsheet_id: str = None) -> dict:
    """Get all records as list of dictionaries"""
    auth_error = ensure_authenticated()
    if auth_error:
        return auth_error
    
    try:
        target_spreadsheet = get_spreadsheet_by_id(spreadsheet_id)
        if not target_spreadsheet:
            return {"status": "error", "error": "No spreadsheet available"}
            
        try:
            worksheet = target_spreadsheet.worksheet(sheet_name)
        except gspread.WorksheetNotFound:
            return {"status": "error", "error": f"Sheet '{sheet_name}' not found"}
        
        records = worksheet.get_all_records()
        
        return {
            "status": "success",
            "records": records,
            "count": len(records),
            "sheet_name": sheet_name,
            "spreadsheet_title": target_spreadsheet.title,
            "message": f"Retrieved {len(records)} records from {sheet_name}"
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}


# --- Run Server ---
if __name__ == "__main__":
    print("Starting OAuth-enabled Google Sheets MCP Server...")

    # Authenticate immediately when server starts
    print("Authenticating at startup...")
    success = authenticate_user()
    if not success:
        print(" Authentication failed, exiting server.")
        sys.exit(1)

    try:
        app.run(
            transport="http",
            host="127.0.0.1",
            port=8000,
            log_level="debug",
        )
    except Exception as e:
        print(" MCP Server failed to start:", e)
        traceback.print_exc()
        sys.exit(1)
