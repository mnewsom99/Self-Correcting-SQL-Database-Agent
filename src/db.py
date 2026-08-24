import os
from sqlalchemy import create_engine, inspect, text
from dotenv import load_dotenv

# Load env variables
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise ValueError("DATABASE_URL environment variable is not set.")

# Create SQLAlchemy engine
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

def get_db_schema() -> str:
    """
    Dynamically retrieves the database schema (tables, columns, types, and foreign keys).
    """
    inspector = inspect(engine)
    schema_info = []
    
    for table_name in inspector.get_table_names():
        columns_info = []
        # Get column details
        columns = inspector.get_columns(table_name)
        for col in columns:
            col_type = str(col['type'])
            nullable = "NULL" if col.get('nullable', True) else "NOT NULL"
            columns_info.append(f"  - {col['name']} ({col_type}) {nullable}")
            
        # Get foreign keys
        fkeys = inspector.get_foreign_keys(table_name)
        fk_info = []
        for fk in fkeys:
            referred_table = fk['referred_table']
            referred_cols = fk['referred_columns']
            constrained_cols = fk['constrained_columns']
            fk_info.append(f"  - FOREIGN KEY ({', '.join(constrained_cols)}) REFERENCES {referred_table}({', '.join(referred_cols)})")
            
        table_schema = f"Table: {table_name}\nColumns:\n" + "\n".join(columns_info)
        if fk_info:
            table_schema += "\nForeign Keys:\n" + "\n".join(fk_info)
        schema_info.append(table_schema)
        
    return "\n\n".join(schema_info)

def execute_query(query: str):
    """
    Executes a SQL query and returns the column headers and result rows,
    or raises an exception if execution fails.
    """
    with engine.connect() as connection:
        # We use connection.begin() or transaction block, or execute raw
        result = connection.execute(text(query))
        
        # If the query is a SELECT statement or returns rows
        if result.returns_rows:
            columns = list(result.keys())
            rows = [dict(zip(columns, row)) for row in result.fetchall()]
            return {
                "status": "success",
                "columns": columns,
                "rows": rows
            }
        else:
            # For INSERT/UPDATE/DELETE or non-SELECT
            # Since this is a query agent, it will mostly execute SELECTs.
            connection.commit()
            return {
                "status": "success",
                "rowcount": result.rowcount
            }
