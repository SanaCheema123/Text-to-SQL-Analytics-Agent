# Ask Your Database


https://github.com/user-attachments/assets/6e76439d-d1ff-4fbb-8c50-cce3bcbbafde


A text to SQL analytics agent. Managers ask questions in plain English, Urdu or Roman Urdu, such as
"Which product lost the most margin last quarter?". The agent writes the SQL, checks it, runs it read only,
and answers with a chart and a short explanation. The SQL is always visible and can be edited and run again.

## How an answer is made

1. **Writing the SQL.** With a free Groq or Google Gemini key, an AI model writes SQLite from a description of
   the tables, columns and example values. When SQLite refuses the query, the error goes back to the model to
   fix it (up to two retries). Without a key, a built in planner answers common business questions about the
   sample company offline, in English, Urdu and Roman Urdu.
2. **Checking it.** Only one SELECT (or WITH) statement is accepted. The database is opened read only and a
   SQLite authorizer refuses anything other than reading. SQLite must be able to plan the query before it runs.
   Queries stop after 8 seconds and return at most 1,000 rows.
3. **Answering.** The chart type follows the result: a line for time trends, bars (with gains and losses in
   different colours) for rankings and changes, a single number for totals. When the AI words the answer, every
   number in its sentence must appear in the result; otherwise a fixed sentence built from the result is used.
   Urdu answers use lakh and crore.

## Sample data

`data/sample_sales.db` is created on first run: an invented appliance and electronics seller with stores, online
and wholesale sales in ten Pakistani cities over the last two years (about 34,000 orders). It has realistic
seasons, yearly price rises, discount campaigns and returns, plus two margin problems in the latest complete
quarter (a supplier cost rise on solar inverters and a deep TV discount campaign) for the agent to find.
The view `sales` has one row per order line with revenue, cost and margin; `returns_detail` covers returns.

## Your own data

Under Data, upload a SQLite file or one or more CSV files (each CSV becomes a table) and switch to it.
Questions about your own data need the AI writer.

## Run

```
python run.py dashboard --port 8100     # http://127.0.0.1:8100
python run.py ask "Top 5 cities by revenue this year"
python run.py check                     # quick offline self test
python -m pytest -q
```

Keys are entered under Settings and stored only in the local `.env` file.

## Layout

```
asksql/
  sampledb.py    sample company database
  guard.py       read only checks and limits
  schema.py      table and column description
  planner.py     built in planner (English, Urdu, Roman Urdu)
  llm.py         Groq and Gemini
  agent.py       question to SQL, result, chart and answer
  explain.py     answers and number checks
  databases.py   uploads, active database, history
  server.py      dashboard API
  web/           dashboard (fonts under the SIL Open Font License)
run.py
tests/
```
