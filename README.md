## 市场数据爬取系统

**功能**：
- **多数据源 class-based 设计**：每个数据源一个类，可在主程序中单独或组合调用。
- **支持 10+ 年历史数据**：默认抓取近 15 年日度数据。
- **断点续传**：每个数据源都有本地状态文件 (`state/*.json`) 记录最后下载日期，下一次只增量更新。
- **全量刷新**：通过 `--refresh` 开关忽略历史状态，重新下载全量数据。

**主要数据源映射**：
- **大盘指数**：`spx`（S&P 500，Yahoo `^GSPC`）、`spy`（S&P 500 ETF，Yahoo `SPY`）、`rut`（Russell 2000，Yahoo `^RUT`）
- **波动率**：`vix`（Yahoo `^VIX`）
- **信用利差**：`hy_oas`（FRED：`BAMLH0A0HYM2`）、`ig_oas`（FRED：`BAMLC0A0CM`）
- **流动性/杠杆**：`fed_balance_sheet`（FRED：`WALCL`，周）、`margin_debt`（FINRA，月）
- **实际利率相关**：
  - `tips10`（10Y TIPS：FRED `DFII10`）
  - `ust10`（10Y 国债：FRED `DGS10`）
- **ETF / 组合**：`gdx`、`gld`、`ibb`、`xbi`（均通过 Yahoo Finance）
- **Alpha Vantage 扩展**：任意 symbol，用法 `av:SPY`（需环境变量 `ALPHAVANTAGE_API_KEY`）。

**安装依赖**：

```bash
pip install -r requirements.txt
```

**使用示例**：

```bash
# 下载 SPX + VIX + Biotech + Gold 相关数据，默认近 15 年，增量更新
python main.py --sources spx vix gdx gld ibb xbi

# 首次或想强制全量重下，使用 refresh
python main.py --sources spx spy qqq hyg iwm rut vix hy_oas ig_oas fear_greed aaii_sentiment fed_balance_sheet margin_debt tips10 ust10 gdx gld ibb xbi --refresh

# 用 Alpha Vantage 下载 SPY（示例，需要设置 ALPHAVANTAGE_API_KEY）
python main.py --sources av:SPY

# 下载完成后入库 MySQL（localhost:3306, schema: us_sec）
python main.py --sources spx vix tips10 --db

# 仅将 data 下已有 CSV 入库（不重新下载）
python main.py --sources spx vix tips10 --load-only

# 日常定时增量（默认回补最近 7 个交易日，防漏数），并入库
python main.py --daily --db

# 如需调整回补窗口（例如 10 个交易日）
python main.py --daily --overlap-trading-days 10 --db
```

数据将保存到 `data/*.csv`，下载状态保存到 `state/*.json`。MySQL 库表自动创建，按日期 upsert（不存在则插入，已存在则更新）。

---

## 数据库配置

### 默认配置

数据库连接配置位于 `db/config.py`，默认值：

```python
host: localhost
port: 3306
user: us_secopr
password: us_sec@Bobo123
database: us_sec
charset: utf8mb4
```

### 环境变量覆盖

可通过环境变量覆盖默认配置：

```bash
# Windows PowerShell
$env:MYSQL_HOST="your_host"
$env:MYSQL_PORT="3306"
$env:MYSQL_USER="your_user"
$env:MYSQL_PASSWORD="your_password"
$env:MYSQL_DATABASE="your_database"

# Linux/Mac
export MYSQL_HOST="your_host"
export MYSQL_PORT="3306"
export MYSQL_USER="your_user"
export MYSQL_PASSWORD="your_password"
export MYSQL_DATABASE="your_database"
```

---

## 数据库表结构（DDL）

### 表命名规则

每个数据源对应一张表，表名由数据源名称转换而来：
- 小写化
- 特殊字符替换为下划线 `_`
- 示例：`spx` → `spx`，`hy_oas` → `hy_oas`，`russell_2000` → `russell_2000`

### 通用表结构

所有表遵循以下结构：

```sql
CREATE TABLE IF NOT EXISTS `table_name` (
  `date` DATE NOT NULL PRIMARY KEY,
  `column1` DOUBLE NULL,
  `column2` DOUBLE NULL,
  ...
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**字段说明**：
- `date`：日期（DATE），主键，不允许 NULL
- 其他列：根据 CSV 列名动态创建，类型为 DOUBLE，允许 NULL

### 所有数据源表 DDL

#### Yahoo Finance 数据源表（价格数据）

所有 Yahoo Finance 数据源表结构相同，包含以下列：

**SPX 表（`spx`）**：
```sql
CREATE TABLE IF NOT EXISTS `spx` (
  `date` DATE NOT NULL PRIMARY KEY,
  `open` DOUBLE NULL,
  `high` DOUBLE NULL,
  `low` DOUBLE NULL,
  `close` DOUBLE NULL,
  `adj_close` DOUBLE NULL,
  `volume` DOUBLE NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**Russell 2000 表（`russell_2000`）**：
```sql
CREATE TABLE IF NOT EXISTS `russell_2000` (
  `date` DATE NOT NULL PRIMARY KEY,
  `open` DOUBLE NULL,
  `high` DOUBLE NULL,
  `low` DOUBLE NULL,
  `close` DOUBLE NULL,
  `adj_close` DOUBLE NULL,
  `volume` DOUBLE NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**VIX 表（`vix`）**：
```sql
CREATE TABLE IF NOT EXISTS `vix` (
  `date` DATE NOT NULL PRIMARY KEY,
  `open` DOUBLE NULL,
  `high` DOUBLE NULL,
  `low` DOUBLE NULL,
  `close` DOUBLE NULL,
  `adj_close` DOUBLE NULL,
  `volume` DOUBLE NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**GDX 表（`yahoo_gdx`）**：
```sql
CREATE TABLE IF NOT EXISTS `yahoo_gdx` (
  `date` DATE NOT NULL PRIMARY KEY,
  `open` DOUBLE NULL,
  `high` DOUBLE NULL,
  `low` DOUBLE NULL,
  `close` DOUBLE NULL,
  `adj_close` DOUBLE NULL,
  `volume` DOUBLE NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**GLD 表（`yahoo_gld`）**：
```sql
CREATE TABLE IF NOT EXISTS `yahoo_gld` (
  `date` DATE NOT NULL PRIMARY KEY,
  `open` DOUBLE NULL,
  `high` DOUBLE NULL,
  `low` DOUBLE NULL,
  `close` DOUBLE NULL,
  `adj_close` DOUBLE NULL,
  `volume` DOUBLE NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**IBB 表（`yahoo_ibb`）**：
```sql
CREATE TABLE IF NOT EXISTS `yahoo_ibb` (
  `date` DATE NOT NULL PRIMARY KEY,
  `open` DOUBLE NULL,
  `high` DOUBLE NULL,
  `low` DOUBLE NULL,
  `close` DOUBLE NULL,
  `adj_close` DOUBLE NULL,
  `volume` DOUBLE NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**XBI 表（`yahoo_xbi`）**：
```sql
CREATE TABLE IF NOT EXISTS `yahoo_xbi` (
  `date` DATE NOT NULL PRIMARY KEY,
  `open` DOUBLE NULL,
  `high` DOUBLE NULL,
  `low` DOUBLE NULL,
  `close` DOUBLE NULL,
  `adj_close` DOUBLE NULL,
  `volume` DOUBLE NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

#### FRED 数据源表（单值时间序列）

所有 FRED 数据源表结构相同，只包含日期和数值两列：

**HY OAS 表（`hy_oas`）**：
```sql
CREATE TABLE IF NOT EXISTS `hy_oas` (
  `date` DATE NOT NULL PRIMARY KEY,
  `value` DOUBLE NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**TIPS 10Y 表（`tips10`）**：
```sql
CREATE TABLE IF NOT EXISTS `tips10` (
  `date` DATE NOT NULL PRIMARY KEY,
  `value` DOUBLE NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**UST 10Y 表（`ust10`）**：
```sql
CREATE TABLE IF NOT EXISTS `ust10` (
  `date` DATE NOT NULL PRIMARY KEY,
  `value` DOUBLE NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

**注意**：
- 列名中的空格会被替换为下划线（如 `adj close` → `adj_close`）
- MySQL 保留字（如 `date`, `value`）会自动添加反引号
- 所有表使用 `date` 作为主键，确保每个日期只有一条记录

### 数据更新策略

使用 `INSERT ... ON DUPLICATE KEY UPDATE` 实现 upsert：
- 如果 `date` 不存在：插入新行
- 如果 `date` 已存在：更新所有非日期列的值

**示例 SQL**：
```sql
INSERT INTO `spx` (`date`, `open`, `high`, `low`, `close`, `adj close`, `volume`)
VALUES ('2024-01-01', 4500.0, 4510.0, 4495.0, 4505.0, 4505.0, 1000000)
ON DUPLICATE KEY UPDATE
  `open` = VALUES(`open`),
  `high` = VALUES(`high`),
  `low` = VALUES(`low`),
  `close` = VALUES(`close`),
  `adj close` = VALUES(`adj close`),
  `volume` = VALUES(`volume`);
```

### 列名处理规则

- 列名自动小写化
- 空格和特殊字符替换为下划线 `_`
- MySQL 保留字（如 `date`, `value`, `key`, `order` 等）自动添加反引号 `` ` ``
- 示例：`adj close` → `adj_close`，`date` → `` `date` ``

---

## 数据库操作示例

### 查询最新数据

```sql
-- 查询 SPX 最新 10 条记录
SELECT * FROM `spx` ORDER BY `date` DESC LIMIT 10;

-- 查询 VIX 和 SPX 的最近数据（JOIN）
SELECT s.`date`, s.`close` AS spx_close, v.`close` AS vix_close
FROM `spx` s
JOIN `vix` v ON s.`date` = v.`date`
ORDER BY s.`date` DESC
LIMIT 10;
```

### 手动创建表（可选）

表会在首次导入数据时自动创建。如需手动创建，可参考上述 DDL 示例。


---

## AAII Historical Backfill (Developer Notes)

For teammate handoff and execution checklist, see:

- `docs/AAII_BACKFILL_RUNBOOK.md`

New CLI options in `main.py`:

- `--aaii-historical-file <path>`: use local AAII history file (`.xls/.xlsx/.csv`) for full backfill.
- `--aaii-cookie <cookie>`: optional cookie for AAII historical xls download when direct request returns 403.

Typical backfill command:

```bash
python main.py --sources aaii_sentiment --refresh --years 25 --aaii-historical-file "D:\\data\\sentiment.xls" --db
```
