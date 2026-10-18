# my-skills

## srs-spec-manager 使用方法
### 支持功能：
1. **BUG 定位**：给了 bugId 或 BUG 链接，要查找/修改其对应的 SRS 规格。
2. **直接查询**：给了项目编号 + SRS 规格ID，要查看规格条目内容。
3. **直接修改**：给了项目编号 + SRS 规格ID + 变更内容，要修改规格并发起评审。
4. **规格描述定位**：给了项目编号 + SRS 1~6 级规格描述，要唯一定位并查询/修改规格。

- 提示：在`bug简介`或`日志信息`中或者直接告诉AI你的需求，AI会根据描述处理规格。

### 参数说明：
- **项目编号**：如 12.5SPR37
- **srs规格id/1-6级规格描述**：如:222442,222440/
1级规格：Routing Protocol Features
2级规格：路由负载分担
3级规格：SPEC支持IPv4 ECMP
4级规格：支持路由快切
5级规格：支持ap成员口down快切
6级规格：1组ecmp路由支持ap 8个成员口down7个快切200ms内完成
- **修改规格描述**：修订后的规格取值/表述，如「产品取值由 Y 改为 (0,200]ms」。
- **覆盖产品**：填「所有产品」或列举具体产品型号；部分产品时必须逐个列出（如 RG-N18010-XH、S6950-128QC）。

### 举例：
- /srs-spec-manager bugId=1727434/http://bugs.ruijie.com.cn/bug_switch/bug/main?bugId=1727434
- /srs-spec-manager bugId=1727434 将所有产品的规格取值改成 (0,200]ms
- /srs-spec-manager bugId=1727434 将S6950-128QC产品的规格取值改成 (0,200]ms
- /srs-spec-manager 项目编号=12.5SPR37 srs规格id=222442 修改规格描述=产品取值由 Y 改为 (0,200]ms 覆盖产品=S6950-128QC

