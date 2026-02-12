import os
import json
import pyodbc
import random
from datetime import datetime, timedelta
from dotenv import load_dotenv
from faker import Faker
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate

# ------------------------------------------------------------------
# 1. SETUP
# ------------------------------------------------------------------
load_dotenv()
fake = Faker('en_IN')

# LLM Setup
llm = ChatGroq(
    temperature=0.4,
    model_name="llama-3.3-70b-versatile",
    groq_api_key=os.getenv("GROQ_API_KEY")
)

ROW_COUNT = 10 

# --- REALISTIC DATA POOL ---
REAL_DATA = {
    "SCH_STATE_CD": [2550, 2551, 2552, 2553], 
    "APPT_TYPE_CD": [4001, 4002, 4003],
    "ACTIVE_STATUS_CD": [188], 
    "CONTRIBUTOR_SYSTEM_CD": [3001, 3002],
    "OE_FORMAT_ID": [50, 51, 89],
    "GENDER_CD": [101, 102],
    "SCH_MEANING": ["APPOINTMENT", "BLOCK"]
}

TABLES = {
    "REFERRAL_ENTITY_RELTN": [
        "REFERRAL_ENTITY_RELTN_ID", "REFERRAL_ID", "PARENT_ENTITY_NAME", "PARENT_ENTITY_ID",
        "CREATE_DT_TM", "ACTIVE_IND", "ACTIVE_STATUS_DT_TM", "ACTIVE_STATUS_PRSNL_ID",
        "ACTIVE_STATUS_CD", "UPDT_ID", "UPDT_DT_TM", "UPDT_TASK", "UPDT_APPLCTX",
        "UPDT_CNT", "LAST_UTC_TS", "INST_ID", "TXN_ID_TEXT"
    ],
    "SCH_EVENT": [
        "VERSION_DT_TM", "APPT_TYPE_CD", "APPT_SYNONYM_CD", "OE_FORMAT_ID", "ORDER_SENTENCE_ID",
        "SCHEDULE_SEQ", "SCH_STATE_CD", "SCH_MEANING", "CONTRIBUTOR_SYSTEM_CD", "APPT_SYNONYM_FREE",
        "APPT_REASON_FREE", "REQ_PRSNL_ID", "CANDIDATE_ID", "NULL_DT_TM", "BEG_EFFECTIVE_DT_TM",
        "END_EFFECTIVE_DT_TM", "ACTIVE_IND", "ACTIVE_STATUS_CD", "ACTIVE_STATUS_DT_TM",
        "ACTIVE_STATUS_PRSNL_ID", "UPDT_DT_TM", "UPDT_APPLCTX", "UPDT_ID", "UPDT_CNT", "UPDT_TASK",
        "RECUR_TYPE_FLAG", "RECUR_PARENT_ID", "RECUR_TEMPLATE_ID", "RECUR_SEQ_NBR", "EVENT_RECUR_ID",
        "PROTOCOL_TYPE_FLAG", "ESO_SEND_IND", "OFFSET_BEG_UNITS", "OFFSET_BEG_UNITS_CD",
        "OFFSET_BEG_UNITS_MEANING", "OFFSET_END_UNITS", "OFFSET_END_UNITS_CD",
        "OFFSET_END_UNITS_MEANING", "OFFSET_EVENT_ID", "OFFSET_FROM_CD", "OFFSET_FROM_MEANING",
        "OFFSET_TYPE_CD", "OFFSET_TYPE_MEANING", "PROTOCOL_PARENT_ID", "PROTOCOL_SEQ_NBR", "GRP_DESC",
        "GRP_CAPACITY", "GRP_NBR_SCHED", "GRP_FLAG", "GRP_CLOSED_IND", "GRP_SHARED_IND",
        "GRP_BEG_DT_TM", "GRP_END_DT_TM", "EVENT_CLASS_CD", "SCH_EVENT_SEQ", "REFER_DT_TM",
        "REFER_PRINTED_IND", "LAST_UTC_TS", "INST_ID", "TXN_ID_TEXT", "ORIG_REQ_END_DT_TM",
        "ORIG_REQ_START_DT_TM", "FIRST_BKD_ASI_DT_TM", "GRACE_PERIOD_VALUE", "GRACE_PERIOD_CD",
        "REQUEST_RANGE_RETAIN_IND", "GRACE_PERIOD_MEANING", "SCH_EVENT_ID"
    ]
}

# ------------------------------------------------------------------
# 2. LLM GENERATION
# ------------------------------------------------------------------
def generate_llm_data(row_count):
    prompt_text = f"""
    Generate realistic synthetic data for: REFERRAL_ENTITY_RELTN and SCH_EVENT.
    
    RULES:
    1. Output VALID JSON. Keys: "REFERRAL_ENTITY_RELTN", "SCH_EVENT".
    2. List of {row_count} rows per key.
    3. DATES: 'BEG_EFFECTIVE_DT_TM' < 'END_EFFECTIVE_DT_TM'.
    
    COLUMNS:
    REFERRAL_ENTITY_RELTN: {json.dumps(TABLES['REFERRAL_ENTITY_RELTN'])}
    SCH_EVENT: {json.dumps(TABLES['SCH_EVENT'])}

    RETURN JSON ONLY.
    """
    try:
        prompt = ChatPromptTemplate.from_template(prompt_text)
        chain = prompt | llm
        response = chain.invoke({})
        content = response.content.strip().replace("```json", "").replace("```", "")
        return json.loads(content)
    except Exception as e:
        print(f"LLM Error: {e}")
        return {}

# ------------------------------------------------------------------
# 3. SMART PROCESSING (Sequence, Time, Ind Fixes)
# ------------------------------------------------------------------
def get_random_time_str():
    dt = fake.date_time_between(start_date='-1y', end_date='now')
    return dt.strftime("%Y-%m-%d %H:%M:%S")

def sanitize_row(row, table_name, index, start_id):
    """
    Args:
        start_id: The starting number for the Primary Key sequence for this batch.
    """
    new_row = {}
    
    start_dt = fake.date_time_between(start_date='-6m', end_date='now')
    end_dt = start_dt + timedelta(minutes=random.choice([15, 30, 60]))
    
    for col, val in row.items():
        col_upper = col.upper()
        
        # --- FIX 1: Codes (Handle 'INITIAL' error) ---
        if col_upper.endswith('_CD'):
            if col_upper in REAL_DATA:
                final_val = random.choice(REAL_DATA[col_upper])
            else:
                if isinstance(val, (int, float)):
                    final_val = int(val)
                elif isinstance(val, str) and val.isdigit():
                    final_val = int(val)
                else:
                    final_val = random.randint(100, 999)
        
        # --- FIX 2: SEQUENTIAL IDs ---
        elif col_upper.endswith('_ID'):
            if col_upper == f"{table_name}_ID":
                # Use the sequence passed from the DB check
                final_val = start_id + index
            else:
                # Foreign keys are still random to look realistic
                final_val = random.randint(100000, 999999)
        
        # --- FIX 3: Indicators (90% Active/1, 10% Inactive/0) ---
        elif col_upper.endswith(('_IND', '_FLAG')):
            # Randomly choose 1 or 0, but weighted heavily towards 1
            final_val = random.choices([1, 0], weights=[0.9, 0.1])[0]
            
        # --- FIX 4: Dates (Strict String Format) ---
        elif col_upper.endswith(('_DT_TM', '_DATE')):
            if col_upper == 'BEG_EFFECTIVE_DT_TM':
                final_val = start_dt.strftime("%Y-%m-%d %H:%M:%S")
            elif col_upper == 'END_EFFECTIVE_DT_TM':
                final_val = end_dt.strftime("%Y-%m-%d %H:%M:%S")
            else:
                final_val = get_random_time_str()

        # --- FIX 5: Numerics ---
        elif col_upper.endswith(('_VALUE', '_UNITS', '_NBR', '_CNT')):
             try:
                 final_val = float(val)
             except:
                 final_val = 0
        
        else:
            final_val = val if val else fake.word()
            
        new_row[col] = final_val

    # Default fillers
    for required_col in TABLES[table_name]:
        if required_col not in new_row:
            if required_col.endswith(('_IND', '_FLAG')): new_row[required_col] = 1
            elif required_col.endswith('_ID'): new_row[required_col] = random.randint(1000,9999)
            else: new_row[required_col] = None

    return new_row

def process_data(llm_data, db_sequences):
    """
    db_sequences: Dictionary containing the next start ID for each table.
    """
    clean_tables = {}
    for table_name in TABLES:
        raw_rows = llm_data.get(table_name, [])
        if not raw_rows:
            raw_rows = [{c: None for c in TABLES[table_name]} for _ in range(ROW_COUNT)]
            
        cleaned_rows = []
        # Get the starting ID for this table
        current_id_start = db_sequences.get(table_name, 1)
        
        for i, row in enumerate(raw_rows):
            cleaned_rows.append(sanitize_row(row, table_name, i, current_id_start))
        
        clean_tables[table_name] = cleaned_rows
    return clean_tables

# ------------------------------------------------------------------
# 4. DATABASE OPERATIONS (Sequence Fetcher & Type Fix)
# ------------------------------------------------------------------
def get_sql_type(col_name):
    col = col_name.upper()
    if col.endswith(('_ID', '_NBR', '_CNT', '_SEQ', '_KEY')): return "BIGINT"
    # --- FIX 6: Date Precision Fix ---
    # DATETIME2(0) removes fractional seconds (.0000000)
    elif col.endswith(('_DT_TM', '_TS', '_DATE')): return "DATETIME2(0)"
    elif col.endswith(('_IND', '_FLAG')): return "BIT"
    elif col.endswith(('_AMT', '_COST', '_VALUE')): return "DECIMAL(18,2)"
    elif col.endswith(('_CD')): return "INT"
    else: return "NVARCHAR(MAX)"

def get_next_id(cursor, table_name):
    """Checks the Max ID in the table to maintain sequence."""
    try:
        # Check if table exists
        cursor.execute(f"SELECT OBJECT_ID(N'dbo.{table_name}', N'U')")
        if not cursor.fetchone()[0]:
            return 1 # Table doesn't exist, start at 1
            
        # Get Max ID
        pk_col = f"{table_name}_ID" # Assuming PK is TableName_ID
        cursor.execute(f"SELECT MAX({pk_col}) FROM {table_name}")
        max_id = cursor.fetchone()[0]
        
        if max_id is None:
            return 1
        return int(max_id) + 1
    except Exception:
        return 1

def ensure_table_and_insert(cursor, table_name, rows):
    if not rows: return

    cols = list(rows[0].keys())
    
    # 1. Check Table
    cursor.execute(f"SELECT OBJECT_ID(N'dbo.{table_name}', N'U')")
    exists = cursor.fetchone()[0]
    
    if not exists:
        print(f"[INFO] Table {table_name} missing. Creating...")
        col_defs = [f"[{c}] {get_sql_type(c)} NULL" for c in cols]
        cursor.execute(f"CREATE TABLE {table_name} ({', '.join(col_defs)})")
        cursor.commit()
    else:
        print(f"[INFO] Table {table_name} exists. Appending data...")

    # 2. Insert Data
    placeholders = ", ".join(["?"] * len(cols))
    sql = f"INSERT INTO {table_name} ({', '.join([f'[{c}]' for c in cols])}) VALUES ({placeholders})"
    
    data = [[r.get(c) for c in cols] for r in rows]
    
    try:
        cursor.executemany(sql, data)
        cursor.commit()
        print(f"[SUCCESS] Appended {len(rows)} rows to {table_name}.")
    except Exception as e:
        print(f"[ERROR] Insert failed for {table_name}: {e}")

# ------------------------------------------------------------------
# 5. MAIN
# ------------------------------------------------------------------
def main():
    conn_str = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={os.getenv('DB_SERVER')};"
        f"DATABASE={os.getenv('DB_NAME')};"
        f"UID={os.getenv('DB_USER')};"
        f"PWD={os.getenv('DB_PASSWORD')}"
    )

    try:
        with pyodbc.connect(conn_str) as conn:
            cursor = conn.cursor()
            
            # A. Fetch Next IDs (To make it sequential)
            print("--- 1. Fetching Sequence Info ---")
            db_sequences = {}
            for table in TABLES:
                next_id = get_next_id(cursor, table)
                db_sequences[table] = next_id
                print(f"   > {table} will start from ID: {next_id}")

            # B. Generate Data
            print("--- 2. Generating Smart Data ---")
            raw_data = generate_llm_data(ROW_COUNT)
            
            # C. Process Data (Pass sequence info)
            print("--- 3. Processing (Fixing IDs, Dates, Inds) ---")
            final_data = process_data(raw_data, db_sequences)

            # D. Database Insert
            print("--- 4. Database Operations ---")
            for table in TABLES:
                ensure_table_and_insert(cursor, table, final_data.get(table, []))
                
    except Exception as e:
        print(f"Connection Error: {e}")

if __name__ == "__main__":
    main()