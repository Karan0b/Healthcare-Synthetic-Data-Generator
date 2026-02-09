import os
import pyodbc
import random
from typing import TypedDict, List
from langchain_groq import ChatGroq
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import JsonOutputParser
from langgraph.graph import StateGraph, END
from faker import Faker
from datetime import datetime, timedelta
from dotenv import load_dotenv

fake = Faker('en_IN')

load_dotenv()

if not os.getenv("GROQ_API_KEY"):
    print(" Error: API Key nahi mili! .env file check karo.")
else:
    print(" API Key Loaded Successfully!")

llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=1.0)


def format_time_no_seconds(date_str):
    try:
        clean_str = date_str.replace("T", " ").split(".")[0]
        try:
            dt = datetime.strptime(clean_str, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            dt = datetime.strptime(clean_str, "%Y-%m-%d %H:%M")
        random_minutes = random.randint(0, 59)
        dt = dt.replace(minute=random_minutes, second=0)
        return dt.strftime("%Y-%m-%d %H:%M")
    except:
        return date_str

def get_next_id(table_name, col_name, default_start=1):
    
    DB_NAME = "ODS"
    try:
        conn = pyodbc.connect("DRIVER={ODBC Driver 17 for SQL Server};SERVER=.;Trusted_Connection=yes;")
        cursor = conn.cursor()
        cursor.execute(f"SELECT * FROM sys.databases WHERE name = '{DB_NAME}'")
        if not cursor.fetchone(): return default_start
        cursor.execute(f"USE {DB_NAME}")
        
        
        clean_table = table_name.replace('dbo.', '')
        cursor.execute(f"SELECT * FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = '{clean_table}'")
        if not cursor.fetchone(): return default_start

        
        cursor.execute(f"SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = '{clean_table}' AND COLUMN_NAME = '{col_name}'")
        if not cursor.fetchone(): return default_start

        
        cursor.execute(f"SELECT MAX([{col_name}]) FROM {table_name}")
        res = cursor.fetchone()
        conn.close()
        
        return default_start if res[0] is None else int(res[0]) + 1
    except:
        return default_start


class GraphState(TypedDict):
    table_name: str
    columns_list: List[str]
    id_column: str
    row_count: int
    start_id: int
    generated_data: list
    db_status: str  
    appt_start_seed: int 

data_gen_prompt = PromptTemplate(
    template="""
    Generate {row_count} rows of JSON data for Table: '{table_name}'.
    Columns required: {columns}
    
    INSTRUCTIONS:
    1. Output MUST be a valid JSON list of dictionaries.
    2. **Dates:** Format strictly 'YYYY-MM-DD HH:MM'.
    3. **Variety:** Randomize Status (Approved, Pending, Rejected) and Types heavily.
    4. **Placeholders:** Use placeholder names, python will replace them.
    
    Note: Do NOT generate '{id_column}' or 'Appointment_ID'.
    
    Output: JSON List only.
    """,
    input_variables=["table_name", "columns", "row_count", "id_column"]
)

def generate_data_node(state: GraphState):
    cols_to_hide = [state['id_column'], "Appointment_ID"]
    cols_for_llm = [c for c in state['columns_list'] if c not in cols_to_hide]
    
    chain = data_gen_prompt | llm | JsonOutputParser()
    
    try:
        result = chain.invoke({
            "table_name": state["table_name"],
            "columns": ", ".join(cols_for_llm),
            "row_count": state["row_count"],
            "id_column": state["id_column"]
        })
        
        rows = result if isinstance(result, list) else result.get("data", [])
        
        current_id = state['start_id']
        
        current_appt_id = state.get('appt_start_seed', 161)
        
        cleaned_data = []
        
        clinic_suffixes = ["General Hospital", "Dental Clinic", "Eye Care Centre", "Polyclinic", "Health Hub", "Nursing Home", "Medicity"]
        
        for row in rows:
            new_row = {}
            new_row[state['id_column']] = current_id
            
            for key, value in row.items():
                new_row[key] = value

            # Appointment ID Logic
            if "Appointment_ID" in state['columns_list']:
                new_row["Appointment_ID"] = current_appt_id
                current_appt_id += 1 

            # Faker Names
            if any(x in state['columns_list'] for x in ["Patient_Name", "Name"]):
                key = next((k for k in new_row.keys() if "Name" in k and k != "Provider_Name" and k != "Clinic_Name"), None)
                if key: new_row[key] = fake.name()
            
            if "Provider_Name" in new_row:
                new_row["Provider_Name"] = "Dr. " + fake.first_name() + " " + fake.last_name()
            
            if any(x in state['columns_list'] for x in ["City", "Location"]):
                key = next((k for k in new_row.keys() if k in ["City", "Location"]), None)
                if key: new_row[key] = fake.city()

            # Clinic Name Logic
            if "Clinic_Name" in state['columns_list']:
                new_row["Clinic_Name"] = f"{fake.last_name()} {random.choice(clinic_suffixes)}"

            # Date Format
            for k, v in new_row.items():
                if isinstance(v, str) and ("-" in v) and (":" in v):
                    new_row[k] = format_time_no_seconds(v)
            
            current_id += 1
            cleaned_data.append(new_row)
            
        return {"generated_data": cleaned_data}
        
    except Exception as e:
        print(f"Gen Error: {e}")
        return {"generated_data": []}

def save_to_sql_server_node(state: GraphState):
    data = state["generated_data"]
    table = state["table_name"]
    DB_NAME = "ODS"
    
    if not data: return {"db_status": "No Data to Save"}

    try:
        conn = pyodbc.connect("DRIVER={ODBC Driver 17 for SQL Server};SERVER=.;Trusted_Connection=yes;")
        cursor = conn.cursor()

        cursor.execute(f"IF NOT EXISTS (SELECT * FROM sys.databases WHERE name = '{DB_NAME}') BEGIN CREATE DATABASE {DB_NAME}; END")
        cursor.execute(f"USE {DB_NAME}")

        if "dbo." not in table: table = f"dbo.[{table}]"

        first_row = data[0]
        sql_cols = []
        
        for col, val in first_row.items():
            if col == state['id_column'] or col == "Appointment_ID": sql_type = "INT"
            elif isinstance(val, int): sql_type = "INT"
            elif isinstance(val, float): sql_type = "DECIMAL(10,2)"
            elif "Date" in col or "Time" in col: 
                sql_type = "NVARCHAR(20)" 
            else: 
                sql_type = "NVARCHAR(MAX)"
            sql_cols.append(f"[{col}] {sql_type}")

        cursor.execute(f"IF OBJECT_ID('{table}', 'U') IS NULL CREATE TABLE {table} ({', '.join(sql_cols)});")
        
        keys = first_row.keys()
        cols_str = ", ".join([f"[{k}]" for k in keys])
        placeholders = ", ".join(["?"] * len(keys))
        insert_sql = f"INSERT INTO {table} ({cols_str}) VALUES ({placeholders})"

        for row in data:
            cursor.execute(insert_sql, tuple(row[k] for k in keys))

        conn.commit()
        conn.close()
        return {"db_status": f"Saved {len(data)} Rows. ID & ApptID Updated from DB."}

    except Exception as e:
        return {"db_status": f"Error: {str(e)}"}

def build_graph():
    workflow = StateGraph(GraphState)
    workflow.add_node("generator", generate_data_node)
    workflow.add_node("saver", save_to_sql_server_node)
    workflow.set_entry_point("generator")
    workflow.add_edge("generator", "saver") 
    workflow.add_edge("saver", END)         
    return workflow.compile()

if __name__ == "__main__":
    
    tables_to_create = [
        {
            "name": "dbo.Referral_Entity_RELTN",
            "columns": ["Referral_ID", "Appointment_ID", "Patient_Name", "Referral_Status", "Referral_Date", "Clinic_Name"],
            "id_column": "Referral_ID",
            "rows": 50, 
            "start_seed": 5001,
            "appt_start_seed": 101
        },
        {
            "name": "dbo.SCH_Event",
            "columns": ["Event_ID", "Event_Type", "Start_Time", "End_Time", "Location", "Provider_Name", "Event_Status"],
            "id_column": "Event_ID",
            "rows": 200,
            "start_seed": 9001
        }
    ]
    
    app = build_graph()

    for table_info in tables_to_create:
        
        start_id = get_next_id(
            table_info["name"], 
            table_info["id_column"], 
            default_start=table_info.get("start_seed", 1)
        )

        
        appt_start_seed = table_info.get("appt_start_seed", 101)
        if "Appointment_ID" in table_info["columns"]:
            appt_start_seed = get_next_id(
                table_info["name"], 
                "Appointment_ID", 
                default_start=table_info.get("appt_start_seed", 101)
            )

        print(f"Generating for {table_info['name']}... Start ID: {start_id}")

        inputs = {
            "table_name": table_info["name"],
            "columns_list": table_info["columns"],
            "id_column": table_info["id_column"],
            "row_count": table_info["rows"],
            "start_id": start_id,
            "generated_data": [],
            "db_status": "Pending",
            "appt_start_seed": appt_start_seed 
        }
        
        final_state = app.invoke(inputs)
        print(f"Result: {final_state['db_status']}")