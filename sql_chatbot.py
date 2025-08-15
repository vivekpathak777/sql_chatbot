import streamlit as st
import sqlite3
import mysql.connector
import os
import re
import tempfile
import requests
import json
import pandas as pd

# ========== Gemini API CONFIG ==========
GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"

# ========== MYSQL TO SQLITE CONVERSION (for file upload) ==========
def mysql_to_sqlite(mysql_sql_path, sqlite_db_path):
    try:
        with open(mysql_sql_path, "r", encoding="utf-8", errors='ignore') as f:
            sql_dump = f.read()
        original_length = len(sql_dump)
        sql_dump = re.sub(r"ENGINE\s*=\s*\w+", "", sql_dump, flags=re.IGNORECASE)
        sql_dump = re.sub(r"AUTO_INCREMENT\s*=\s*\d+", "", sql_dump, flags=re.IGNORECASE)
        sql_dump = re.sub(r"DEFAULT\s+CHARSET\s*=\s*\w+", "", sql_dump, flags=re.IGNORECASE)
        sql_dump = re.sub(r"COLLATE\s*=\s*[\w_]+", "", sql_dump, flags=re.IGNORECASE)
        sql_dump = re.sub(r"\bUNSIGNED\b", "", sql_dump, flags=re.IGNORECASE)
        sql_dump = re.sub(r"\bZEROFILL\b", "", sql_dump, flags=re.IGNORECASE)
        sql_dump = sql_dump.replace("`", '"')
        sql_dump = re.sub(r"--[^\r\n]*", "", sql_dump)
        sql_dump = re.sub(r"/\*.*?\*/", "", sql_dump, flags=re.DOTALL)
        sql_dump = re.sub(r"^SET\s+.*?;", "", sql_dump, flags=re.MULTILINE | re.IGNORECASE)
        sql_dump = re.sub(r"^DELIMITER\s+.*?$", "", sql_dump, flags=re.MULTILINE)
        sql_dump = re.sub(r",\s*KEY\s+\w+\s*\([^)]+\)", "", sql_dump, flags=re.IGNORECASE)
        sql_dump = re.sub(r"^\s*KEY\s+\w+\s*\([^)]+\),?\s*$", "", sql_dump, flags=re.MULTILINE | re.IGNORECASE)
        sql_dump = re.sub(r",\s*UNIQUE\s+KEY\s+\w+\s*\([^)]+\)", "", sql_dump, flags=re.IGNORECASE)
        sql_dump = re.sub(r",\s*INDEX\s+\w+\s*\([^)]+\)", "", sql_dump, flags=re.IGNORECASE)
        temp_cleaned_sql = tempfile.NamedTemporaryFile(delete=False, suffix='.sql', mode='w', encoding='utf-8')
        temp_cleaned_sql.write(sql_dump)
        temp_cleaned_sql.close()
        conn = sqlite3.connect(sqlite_db_path)
        cursor = conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON;")
        executed_statements = 0
        failed_statements = 0
        with open(temp_cleaned_sql.name, "r", encoding="utf-8") as sql_file:
            sql_content = sql_file.read()
            statements = []
            current_statement = ""
            in_string = False
            string_char = None
            for char in sql_content:
                if char in ('"', "'") and not in_string:
                    in_string = True
                    string_char = char
                elif char == string_char and in_string:
                    in_string = False
                    string_char = None
                elif char == ';' and not in_string:
                    statements.append(current_statement.strip())
                    current_statement = ""
                    continue
                current_statement += char
            if current_statement.strip():
                statements.append(current_statement.strip())
            for stmt in statements:
                if stmt and not stmt.isspace():
                    try:
                        cursor.execute(stmt)
                        executed_statements += 1
                    except sqlite3.Error as e:
                        failed_statements += 1
                        if "table" in stmt.lower() and "create" in stmt.lower():
                            st.warning(f"Failed to create table: {str(e)[:100]}")
        conn.commit()
        conn.close()
        os.unlink(temp_cleaned_sql.name)
        stats = {
            "executed_statements": executed_statements,
            "failed_statements": failed_statements,
            "original_size": original_length,
            "processed_size": len(sql_dump)
        }
        return True, f"Database loaded successfully. {executed_statements} statements executed, {failed_statements} failed.", stats
    except Exception as e:
        return False, f"Failed to load .sql file: {str(e)}", {}

# ========== MYSQL DIRECT CONNECTION ==========
def connect_to_mysql(host, port, user, password, database):
    """
    Connect directly to MySQL database and return connection object
    """
    try:
        connection = mysql.connector.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database,
            autocommit=False
        )
        if connection.is_connected():
            return True, connection, f"Successfully connected to MySQL database '{database}'"
        else:
            return False, None, "Failed to connect to MySQL database"
    except mysql.connector.Error as e:
        return False, None, f"MySQL connection error: {str(e)}"
    except Exception as e:
        return False, None, f"Connection error: {str(e)}"

def get_mysql_schema_detailed(conn):
    """
    Get detailed schema information from MySQL database
    """
    schema = {}
    cursor = conn.cursor()
    
    try:
        # Get all tables
        cursor.execute("SHOW TABLES")
        tables = [row[0] for row in cursor.fetchall()]
        
        for table in tables:
            try:
                # Get column information
                cursor.execute(f"DESCRIBE `{table}`")
                columns_info = cursor.fetchall()
                
                # Get row count
                cursor.execute(f"SELECT COUNT(*) FROM `{table}`")
                row_count = cursor.fetchone()[0]
                
                # Get sample data (first 3 rows)
                cursor.execute(f"SELECT * FROM `{table}` LIMIT 3")
                sample_data = cursor.fetchall()
                
                # Parse column information
                columns = {}
                for col in columns_info:
                    col_name = col[0]
                    col_type = col[1]
                    is_nullable = col[2] == 'YES'
                    default_val = col[4]
                    is_primary = col[3] == 'PRI'
                    
                    columns[col_name] = {
                        "type": col_type,
                        "not_null": not is_nullable,
                        "default": default_val,
                        "primary_key": is_primary
                    }
                
                schema[table] = {
                    "columns": columns,
                    "row_count": row_count,
                    "sample_data": sample_data[:3] if sample_data else []
                }
            except Exception as e:
                st.warning(f"Could not analyze table '{table}': {str(e)}")
                schema[table] = {"error": str(e)}
    
    except Exception as e:
        st.error(f"Error getting schema: {str(e)}")
        return {}
    
    finally:
        cursor.close()
    
    return schema

def get_db_schema_detailed(conn, db_type="sqlite"):
    """
    Get schema for both SQLite and MySQL databases
    """
    if db_type == "mysql":
        return get_mysql_schema_detailed(conn)
    
    # SQLite schema (existing code)
    schema = {}
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
    tables = [row[0] for row in cursor.fetchall()]
    for table in tables:
        try:
            cursor.execute(f"PRAGMA table_info('{table}');")
            columns_info = cursor.fetchall()
            cursor.execute(f"SELECT COUNT(*) FROM '{table}';")
            row_count = cursor.fetchone()[0]
            cursor.execute(f"SELECT * FROM '{table}' LIMIT 3;")
            sample_data = cursor.fetchall()
            schema[table] = {
                "columns": {col[1]: {"type": col[2], "not_null": col[3], "default": col[4], "primary_key": col[5]} 
                           for col in columns_info},
                "row_count": row_count,
                "sample_data": sample_data[:3] if sample_data else []
            }
        except Exception as e:
            st.warning(f"Could not analyze table '{table}': {str(e)}")
            schema[table] = {"error": str(e)}
    return schema

def verify_database_content(conn, db_type="sqlite"):
    """
    Verify database content for both MySQL and SQLite
    """
    cursor = conn.cursor()
    
    try:
        if db_type == "mysql":
            cursor.execute("SHOW TABLES")
            tables = [row[0] for row in cursor.fetchall()]
            table_count = len(tables)
        else:
            cursor.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
            table_count = cursor.fetchone()[0]
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';")
            tables = [row[0] for row in cursor.fetchall()]
        
        if table_count == 0:
            return False, "No tables found in database"
        
        tables_with_data = 0
        for table in tables:
            try:
                if db_type == "mysql":
                    cursor.execute(f"SELECT COUNT(*) FROM `{table}`")
                else:
                    cursor.execute(f"SELECT COUNT(*) FROM '{table}'")
                count = cursor.fetchone()[0]
                if count > 0:
                    tables_with_data += 1
            except:
                pass
        
        return True, f"Found {table_count} tables, {tables_with_data} with data"
    
    finally:
        cursor.close()

def sanitize_sql(sql_query):
    dangerous_patterns = [
        r"\bDROP\s+DATABASE\b",
        r"\bDROP\s+SCHEMA\b",
        r"\bPRAGMA\s+(?!table_info)",  # Allow table_info pragma
        r"\bATTACH\s+DATABASE\b",
        r"\bDETACH\s+DATABASE\b",
        r"\bVACUUM\b",
        r"\bREINDEX\b",
        r"\bEXEC\b",
        r"\bEVAL\b"
    ]
    for pattern in dangerous_patterns:
        if re.search(pattern, sql_query, re.IGNORECASE):
            return False, f"Blocked dangerous SQL operation matching: {pattern}"
    return True, ""

def call_gemini(messages, api_key, max_retries=2):
    headers = {
        "Content-Type": "application/json",
        "X-goog-api-key": api_key
    }
    data = {
        "contents": messages,
        "generationConfig": {
            "temperature": 0.1,
            "maxOutputTokens": 1000
        }
    }
    for attempt in range(max_retries + 1):
        try:
            response = requests.post(GEMINI_API_URL, headers=headers, data=json.dumps(data), timeout=30)
            if response.status_code == 200:
                result = response.json()
                try:
                    return result["candidates"][0]["content"]["parts"][0]["text"]
                except (KeyError, IndexError) as e:
                    return f"Gemini response parsing error: {str(e)}"
            else:
                error_msg = f"Gemini API error (attempt {attempt + 1}): HTTP {response.status_code}"
                if attempt == max_retries:
                    return f"{error_msg} - {response.text[:200]}"
        except requests.RequestException as e:
            if attempt == max_retries:
                return f"Network error calling Gemini: {str(e)}"
    return "Failed to get response from Gemini API after retries"

def get_sql_from_question(question, history, schema, api_key, db_type="sqlite"):
    schema_description = ""
    for table, info in schema.items():
        if "error" in info:
            continue
        schema_description += f"\nTable: {table}\n"
        schema_description += f"  Row count: {info.get('row_count', 'unknown')}\n"
        schema_description += "  Columns:\n"
        for col_name, col_info in info.get('columns', {}).items():
            schema_description += f"    - {col_name} ({col_info.get('type', 'unknown')})"
            if col_info.get('primary_key'):
                schema_description += " [PRIMARY KEY]"
            schema_description += "\n"
        if info.get('sample_data'):
            schema_description += "  Sample data (first few rows):\n"
            for row in info.get('sample_data', [])[:2]:
                schema_description += f"    {row}\n"
    
    db_syntax = "MySQL" if db_type == "mysql" else "SQLite"
    quote_char = "`" if db_type == "mysql" else '"'
    
    system_prompt = f"""You are an expert SQL query generator. Convert natural language questions into precise {db_syntax} queries.

IMPORTANT RULES:
1. Use ONLY the exact table and column names provided in the schema below
2. Do not invent or assume column names that don't exist
3. Use {quote_char} for table/column names if they contain special characters or spaces
4. Return ONLY the SQL query, no explanations or markdown formatting
5. If you're unsure about column names, use SELECT * first to explore
6. Do NOT include any prefixes like "mysql", "sqlite", or any other text before the SQL query
7. Start directly with SELECT, INSERT, UPDATE, DELETE, CREATE, etc.
8. Use {db_syntax} syntax and functions

DATABASE SCHEMA:
{schema_description}

The database uses {db_syntax} syntax. Be precise with column and table names."""
    
    history_context = ""
    if history:
        history_context = "\nRecent conversation:\n"
        for h in history[-3:]:
            history_context += f"Q: {h['question']}\nSQL: {h['sql']}\n"
    user_prompt = f"{system_prompt}{history_context}\n\nQuestion: {question}\n\nSQL Query:"
    messages = [{"parts": [{"text": user_prompt}]}]
    sql_query = call_gemini(messages, api_key)
    sql_query = sql_query.strip()
    sql_query = re.sub(r'^```sql\s*\n?', '', sql_query, flags=re.IGNORECASE)
    sql_query = re.sub(r'^```\s*\n?', '', sql_query)
    sql_query = re.sub(r'\n?```', '', sql_query)
    sql_query = re.sub(r'^(mysql|sqlite|ite|sql):\s*', '', sql_query, flags=re.IGNORECASE)
    sql_query = re.sub(r'^(mysql|sqlite|ite|sql)\s+', '', sql_query, flags=re.IGNORECASE)
    sql_keywords = ['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'CREATE', 'DROP', 'ALTER', 'WITH']
    lines = sql_query.split('\n')
    cleaned_lines = []
    sql_started = False
    for line in lines:
        line = line.strip()
        if not sql_started:
            if any(line.upper().startswith(keyword) for keyword in sql_keywords):
                sql_started = True
                cleaned_lines.append(line)
        else:
            cleaned_lines.append(line)
    sql_query = '\n'.join(cleaned_lines).strip()
    return sql_query

def explain_results(question, sql_query, rows, colnames, history, api_key):
    if rows and colnames:
        result_summary = f"Query returned {len(rows)} rows with columns: {', '.join(colnames)}\n"
        if len(rows) <= 5:
            result_summary += "All results:\n"
            for i, row in enumerate(rows, 1):
                row_str = ", ".join([f"{colnames[j]}: {row[j]}" for j in range(len(colnames))])
                result_summary += f"  Row {i}: {row_str}\n"
        else:
            result_summary += "Sample results (first 5 rows):\n"
            for i, row in enumerate(rows[:5], 1):
                row_str = ", ".join([f"{colnames[j]}: {row[j]}" for j in range(len(colnames))])
                result_summary += f"  Row {i}: {row_str}\n"
            result_summary += f"... and {len(rows) - 5} more rows"
    else:
        result_summary = "Query executed successfully (no data returned - likely an INSERT/UPDATE/DELETE operation)"
    user_prompt = f"""Explain the following SQL query results in a clear, conversational way:

Question: {question}
SQL Query: {sql_query}

Results:
{result_summary}

Provide a bullet-point explanation that:
1. Summarizes what the query did
2. Explains the key findings in simple terms
3. Highlights any interesting patterns or insights
4. Uses business/user-friendly language

Keep it concise and helpful."""
    messages = [{"parts": [{"text": user_prompt}]}]
    explanation = call_gemini(messages, api_key)
    return explanation

# ========== STREAMLIT APP ==========
st.set_page_config(page_title="SQL Q&A Chatbot", layout="wide")
st.title("💬 Natural Language SQL Q&A Chatbot")
st.markdown("""
Connect to your MySQL database directly or upload a MySQL `.sql` file.  
Ask questions in plain English and get SQL-powered answers with explanations.
""")

# Create main layout columns
left_col, right_col = st.columns([1, 3])

with left_col:
    st.markdown("### 🔑 API Configuration")
    gemini_api_key = st.text_input(
        "Enter your Gemini API Key:",
        type="password",
        help="Get your API key from Google AI Studio"
    )
    if gemini_api_key:
        st.success("✅ API Key provided")
    else:
        st.error("❌ API Key required")
    
    st.markdown("---")
    
    # Database Connection Method Toggle
    st.markdown("### 🔌 Choose Connection Method")
    connection_method = st.radio(
        "Select how to connect to your database:",
        ["🔗 Connect to MySQL Database", "📁 Upload SQL File"],
        key="connection_method"
    )
    
    if connection_method == "🔗 Connect to MySQL Database":
        st.markdown("#### MySQL Database Details")
        mysql_host = st.text_input("Host:", value="localhost", help="MySQL server host")
        mysql_port = st.number_input("Port:", value=3306, min_value=1, max_value=65535, help="MySQL server port")
        mysql_user = st.text_input("Username:", help="MySQL username")
        mysql_password = st.text_input("Password:", type="password", help="MySQL password")
        mysql_database = st.text_input("Database Name:", help="Name of the database to connect to")
        
        mysql_connect_button = st.button("🔌 Connect to MySQL", key="mysql_connect")
    else:
        st.markdown("#### Upload SQL File")
        sql_file = st.file_uploader("Upload your MySQL .sql file", type=["sql"], key="sql_file_uploader")

with right_col:
    # Session state setup
    if "db_ready" not in st.session_state:
        st.session_state["db_ready"] = False
    if "db_type" not in st.session_state:
        st.session_state["db_type"] = "sqlite"  # "sqlite" or "mysql"
    if "sqlite_db_path" not in st.session_state:
        st.session_state["sqlite_db_path"] = None
    if "mysql_conn" not in st.session_state:
        st.session_state["mysql_conn"] = None
    if "history" not in st.session_state:
        st.session_state["history"] = []
    if "conn" not in st.session_state:
        st.session_state["conn"] = None
    if "schema" not in st.session_state:
        st.session_state["schema"] = None
    if "show_schema" not in st.session_state:
        st.session_state["show_schema"] = True
    if "active_qa" not in st.session_state:
        st.session_state["active_qa"] = None

    # Check if API key is provided
    if not gemini_api_key:
        st.warning("👈 Please provide your Gemini API key to continue.")
        st.stop()

    # Handle MySQL connection
    if connection_method == "🔗 Connect to MySQL Database" and mysql_connect_button:
        if not all([mysql_host, mysql_user, mysql_database]):
            st.error("❌ Please fill in all required MySQL connection details (Host, Username, Database Name)")
        else:
            with st.spinner("Connecting to MySQL database..."):
                success, conn, msg = connect_to_mysql(mysql_host, mysql_port, mysql_user, mysql_password, mysql_database)
                
                if success:
                    # Verify database content
                    content_ok, content_msg = verify_database_content(conn, "mysql")
                    
                    if content_ok:
                        st.session_state["db_ready"] = True
                        st.session_state["db_type"] = "mysql"
                        st.session_state["mysql_conn"] = conn
                        st.session_state["conn"] = conn
                        st.session_state["schema"] = get_db_schema_detailed(conn, "mysql")
                        st.session_state["show_schema"] = True
                        st.success(f"✅ {msg}")
                        st.info(f"📊 {content_msg}")
                    else:
                        st.error(f"❌ Connected but {content_msg}")
                        conn.close()
                else:
                    st.error(f"❌ {msg}")

    # Handle SQL file upload
    elif connection_method == "📁 Upload SQL File" and sql_file and not st.session_state["db_ready"]:
        with st.spinner("Processing SQL file..."):
            with tempfile.NamedTemporaryFile(delete=False, suffix='.sql') as temp_sql:
                temp_sql.write(sql_file.read())
                temp_sql_path = temp_sql.name
            temp_sqlite_db = tempfile.NamedTemporaryFile(delete=False, suffix='.sqlite')
            temp_sqlite_db_path = temp_sqlite_db.name
            temp_sqlite_db.close()
            success, msg, stats = mysql_to_sqlite(temp_sql_path, temp_sqlite_db_path)
            if success:
                conn = sqlite3.connect(temp_sqlite_db_path, check_same_thread=False)
                content_ok, content_msg = verify_database_content(conn, "sqlite")
                if content_ok:
                    st.session_state["db_ready"] = True
                    st.session_state["db_type"] = "sqlite"
                    st.session_state["sqlite_db_path"] = temp_sqlite_db_path
                    st.session_state["conn"] = conn
                    st.session_state["schema"] = get_db_schema_detailed(conn, "sqlite")
                    st.session_state["show_schema"] = True
                    st.success(f"✅ {msg}")
                    st.info(f"📊 {content_msg}")
                else:
                    st.error(f"❌ Database loaded but {content_msg}")
                    conn.close()
            else:
                st.error(f"❌ {msg}")
            os.unlink(temp_sql_path)

    # Schema display
    if st.session_state["db_ready"] and st.session_state["schema"]:
        col_schema1, col_schema2 = st.columns([1, 4])
        with col_schema1:
            if st.button("🔄 Toggle Schema View"):
                st.session_state["show_schema"] = not st.session_state["show_schema"]
        with col_schema2:
            db_type_display = "MySQL" if st.session_state["db_type"] == "mysql" else "SQLite"
            st.write(f"📋 {db_type_display} Database Schema" + (" (Hidden)" if not st.session_state["show_schema"] else " (Visible)"))
        
        if st.session_state["show_schema"]:
            with st.expander("📋 Database Schema Details", expanded=True):
                for table, info in st.session_state["schema"].items():
                    if "error" not in info:
                        st.markdown(f"**🗂️ {table}** ({info.get('row_count', 0)} rows)")
                        cols = list(info.get('columns', {}).keys())
                        col_details = []
                        for col_name, col_info in info.get('columns', {}).items():
                            col_detail = f"`{col_name}` ({col_info.get('type', 'unknown')})"
                            if col_info.get('primary_key'):
                                col_detail += " 🔑"
                            col_details.append(col_detail)
                        for i in range(0, len(col_details), 3):
                            chunk = col_details[i:i+3]
                            st.markdown(f"   {' | '.join(chunk)}")
                        if info.get('sample_data'):
                            sample_df = pd.DataFrame(
                                info.get('sample_data', []),
                                columns=list(info.get('columns', {}).keys())
                            )
                            st.markdown("   *Sample data:*")
                            st.dataframe(sample_df, use_container_width=True, height=100)
                        st.markdown("---")

    # Main chat interface
    if st.session_state["db_ready"]:
        db_type_display = "MySQL" if st.session_state["db_type"] == "mysql" else "SQLite"
        st.success(f"🗄️ {db_type_display} Database ready! You can now ask questions.")

        # Display chat history (excluding current active QA)
        if st.session_state["history"]:
            st.markdown("#### 📜 Previous Q&A")
            for idx, h in enumerate(st.session_state["history"], 1):
                with st.expander(f"Q{idx}: {h['question'][:60]}...", expanded=False):
                    st.code(h['sql'], language='sql')
                    st.markdown(h['answer'])

        # Question input section
        st.markdown("#### 🤔 Ask a new question")
        question = st.text_input(
            "Your question:",
            placeholder="e.g., 'How many customers do we have?' or 'Show me the top 5 products by sales'",
            key="user_question"
        )

        # Submit button logic
        if st.button("🔍 Submit", key="submit_question") and question:
            # STEP 1: Move current active Q&A to history (if exists)
            if st.session_state["active_qa"] is not None:
                history_entry = {
                    "question": st.session_state["active_qa"]["question"],
                    "sql": st.session_state["active_qa"]["sql"],
                    "answer": st.session_state["active_qa"]["answer"]
                }
                st.session_state["history"].append(history_entry)

            # STEP 2: Process the new question
            with st.spinner("Generating SQL query..."):
                sql_query = get_sql_from_question(
                    question, 
                    st.session_state["history"], 
                    st.session_state["schema"], 
                    gemini_api_key, 
                    st.session_state["db_type"]
                )
                if "error" in sql_query.lower() and ("gemini" in sql_query.lower() or "api" in sql_query.lower()):
                    st.error(f"❌ Failed to generate SQL: {sql_query}")
                    st.stop()

            # STEP 3: Safety check
            safe, warning = sanitize_sql(sql_query)
            if not safe:
                st.error(f"🚫 Unsafe SQL detected: {warning}")
                st.stop()

            # STEP 4: Execute query
            with st.spinner("Executing query..."):
                conn = st.session_state["conn"]
                cursor = conn.cursor()
                try:
                    cursor.execute(sql_query)
                    if sql_query.strip().upper().startswith("SELECT"):
                        rows = cursor.fetchall()
                        colnames = [d[0] for d in cursor.description] if cursor.description else []
                    else:
                        rows, colnames = [], []
                        affected = cursor.rowcount
                        conn.commit()

                    # STEP 5: Get AI explanation
                    with st.spinner("Generating explanation..."):
                        answer = explain_results(question, sql_query, rows, colnames, st.session_state["history"], gemini_api_key)

                    # STEP 6: Set new active Q&A
                    st.session_state["active_qa"] = {
                        "question": question,
                        "sql": sql_query,
                        "answer": answer,
                        "rows": rows,
                        "colnames": colnames
                    }

                    # STEP 7: Force rerun to show the results immediately
                    st.rerun()

                except Exception as e:
                    st.error(f"❌ Error executing SQL: {str(e)}")
                    st.info("💡 Try rephrasing your question or check if the table/column names are correct.")
                    if "syntax error" in str(e).lower():
                        st.code(f"Problematic SQL:\n{sql_query}", language='sql')
                finally:
                    cursor.close()

        # Display current active Q&A (if exists)
        if st.session_state["active_qa"] is not None:
            st.markdown("#### 📝 Current Q&A")
            st.markdown(f"**🤔 Question:** {st.session_state['active_qa']['question']}")
            st.markdown("**🔧 Generated SQL Query:**")
            st.code(st.session_state["active_qa"]["sql"], language='sql')
            
            # Show query results
            if st.session_state["active_qa"]["rows"] is not None and st.session_state["active_qa"]["colnames"] is not None:
                if st.session_state["active_qa"]["rows"]:
                    df = pd.DataFrame(st.session_state["active_qa"]["rows"], columns=st.session_state["active_qa"]["colnames"])
                    st.markdown("**📊 Query Results:**")
                    st.dataframe(df, use_container_width=True)
                else:
                    st.info("ℹ️ No results found.")
            
            st.markdown("**🤖 AI Explanation:**")
            st.markdown(st.session_state["active_qa"]["answer"])

    else:
        st.info("👈 Please configure your database connection to begin chatting with your data!")

st.markdown("---")
st.markdown("*Made by 🤖 Vivek Pathak | 🚀 Powered by Gemini API & Streamlit*")