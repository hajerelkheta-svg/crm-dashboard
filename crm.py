from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import pandas as pd
import gspread
from google.oauth2.service_account import Credentials

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

SCOPES = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
MAP_SHEET_URL = "https://docs.google.com/spreadsheets/d/1LEUuUzwmXVxdQR58JkHmuhooqzD16XSP1y0xktxBU7U/edit?gid=0#gid=0"

ACTION_GROUPS = [
    {"date_idx": 9,  "type_idx": 11, "res_idx": 12, "det_idx": 13}, 
    {"date_idx": 17, "type_idx": 19, "res_idx": 20, "det_idx": 21}, 
    {"date_idx": 25, "type_idx": 27, "res_idx": 28, "det_idx": 29}, 
    {"date_idx": 33, "type_idx": 35, "res_idx": 36, "det_idx": 37}, 
    {"date_idx": 41, "type_idx": 43, "res_idx": 44, "det_idx": 45}, 
]
VALID_ACTION_TYPES = ["New Message", "Follow up Message", "New Call", "Follow up Call", "Inbound Message", "Inbound Call", "Whatsapp Sender"]

def get_gspread_client():
    creds = Credentials.from_service_account_file("secrets.json", scopes=SCOPES)
    return gspread.authorize(creds)

class LoginRequest(BaseModel):
    username: str
    password: str

@app.post("/api/login")
def login(req: LoginRequest):
    try:
        client = get_gspread_client()
        map_sheet = client.open_by_url(MAP_SHEET_URL)
        users_sheet = map_sheet.worksheet("Sheet2") 
        users_data = users_sheet.get_all_records()
        
        for user in users_data:
            # تنظيف الأعمدة من أي مسافات أو اختلاف في الحروف عشان يقرا شيتك 100% صح
            clean_user = {str(k).strip().lower(): v for k, v in user.items()}
            
            sheet_user = str(clean_user.get('gmail', '')).strip()
            sheet_pass = str(clean_user.get('password', '')).strip()
            sheet_role = str(clean_user.get('role', 'Coordinator')).strip()
            sheet_name = str(clean_user.get('name', '')).strip()
            
            # لو الإيميل موجود في الشيت
            if sheet_user == req.username:
                # لو أدمن يدخل فوراً، لو لأ لازم باسوورد
                if sheet_role.lower() == 'admin' or sheet_pass == req.password:
                    final_role = 'Admin' if sheet_role.lower() == 'admin' else 'Coordinator'
                    return {
                        "success": True,
                        "role": final_role,
                        "coordinator": sheet_name
                    }
                    
        return {"success": False, "message": "Error"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

class DataRequest(BaseModel):
    target: str
    start_date: str
    end_date: str

@app.post("/api/data")
def get_all_data(req: DataRequest):
    try:
        client = get_gspread_client()
        map_sheet = client.open_by_url(MAP_SHEET_URL).sheet1
        mapping_df = pd.DataFrame(map_sheet.get_all_records())
        mapping_df.columns = [col.strip().title() for col in mapping_df.columns]
        
        all_actions = []
        all_dists = []

        for _, row in mapping_df.iterrows():
            agent_name = str(row.get('Sales')).strip()
            coordinator = str(row.get('Coordinator')).strip()
            crm_url = row.get('Link')
            
            if not crm_url or "docs.google.com" not in str(crm_url): continue
            
            try:
                crm_sheet = client.open_by_url(crm_url).sheet1
                raw_data = crm_sheet.get_all_values()
                
                if len(raw_data) < 7: continue
                df_raw = pd.DataFrame(raw_data[6:])
                
                dist_df = df_raw[[0]].copy()
                dist_df.columns = ['Date']
                dist_df['Sales'] = agent_name
                dist_df['Coordinator'] = coordinator
                dist_df = dist_df[dist_df['Date'].astype(str).str.strip() != '']
                all_dists.append(dist_df)
                
                for group in ACTION_GROUPS:
                    if df_raw.shape[1] > max(group['date_idx'], group['type_idx'], group['res_idx'], group['det_idx']):
                        sub_df = df_raw[[group['date_idx'], group['type_idx'], group['res_idx'], group['det_idx']]].copy()
                        sub_df.columns = ['Date', 'Type', 'Result', 'Details']
                        sub_df['Sales'] = agent_name
                        sub_df['Coordinator'] = coordinator
                        all_actions.append(sub_df)
            except Exception:
                continue

        dists = pd.concat(all_dists, ignore_index=True) if all_dists else pd.DataFrame(columns=['Date', 'Sales', 'Coordinator'])
        dists['Date'] = pd.to_datetime(dists['Date'], errors='coerce')
        dists = dists.dropna(subset=['Date'])
        dists['DateStr'] = dists['Date'].dt.strftime('%Y-%m-%d')
        
        actions = pd.concat(all_actions, ignore_index=True) if all_actions else pd.DataFrame(columns=['Date', 'Type', 'Result', 'Details', 'Sales', 'Coordinator'])
        actions['Date'] = pd.to_datetime(actions['Date'], errors='coerce')
        actions = actions.dropna(subset=['Date'])
        actions['DateStr'] = actions['Date'].dt.strftime('%Y-%m-%d')
        actions['Type'] = actions['Type'].astype(str).str.strip()
        actions['Result'] = actions['Result'].astype(str).str.strip()
        actions['Details'] = actions['Details'].astype(str).str.strip()
        actions = actions[actions['Type'].isin(VALID_ACTION_TYPES)]

        return {
            "success": True,
            "distributions": dists[['DateStr', 'Sales', 'Coordinator']].to_dict('records'),
            "actions": actions[['DateStr', 'Sales', 'Type', 'Result', 'Details', 'Coordinator']].to_dict('records')
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))