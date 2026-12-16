# 文档体系合并：四棵 docs 树统一迁入根目录 `docs/`（按文档类型组织）

## 背景

当前文档分散在 4 个已跟踪的 docs 树：`docs/prd/`（4 篇 PRD）、`web/docs/`（30 篇，顾客端）、`app/docs/`（27 篇，商家端）、`app/backend/docs/`（17 篇 + 40 张截图，后端）。跨树链接深度不一（已存在 1 处断链），索引分散。用户要求全部合并进根 `docs/` 并修好索引，**按文档类型组织**（已确认）。

## 目标结构

```
docs/
├── README.md                     # 新建：总索引（阅读顺序 PRD→features/api→ADR→changes + 全景导航）
├── prd/                          # 原地不动（4 篇，仅改出站链接）
├── adr/                          # 三端 ADR 扁平合并，文件名加端前缀
│   ├── README.md                 # 合并三端索引：统一规则（三份规则文本相同）+ 三端列表表（加"端"列）
│   ├── web-0001-tech-stack-tbd.md … web-0004-scan-entry-flutter-web.md
│   ├── app-0001-tech-stack-tbd.md … app-0004-embedded-payment-listener.md
│   └── backend-0001-backend-tech-stack.md、backend-0002-vmq-table-checkout.md
├── api/                          # 全部接口文档扁平合并，双侧加前缀（backend=正式版，web=顾客草案）
│   ├── README.md                 # 以后端正式版 README 为基，并入 web 版顾客侧错误码汇总表、app 版"商家 App 集成约定"节，注明草案与正式版冲突以正式为准
│   ├── backend-{auth,merchant-auth,menu,orders,merchant,stats,checkout,payment-listener,test-tools}.md
│   └── web-{session,table,menu,order,service-call}.md
├── features/                     # f-w0xx 与 f-m0xx 前缀天然不冲突，按端分子目录保留各自索引
│   ├── web/                      # README + f-w001~f-w015（15 篇）
│   └── app/                      # README（并入原 app/docs/spec/README.md 的"全局约定/待评审"内容）+ f-m001~f-m012
├── changes/                      # 三端登记日志统一入口
│   ├── README.md                 # 新建：统一登记规则（"凡修改即登记"）+ 指向三端日志
│   ├── web/README.md             # 原表原样；详情 web-2026-11-06-扫码入口切换….md
│   ├── app/README.md             # 原表原样；详情 app-001~007-*.md（加端前缀防未来撞名）
│   └── backend.md                # 原 app/backend/docs/spec/changes.md（表 + 补记）
├── integration/README.md         # 原 web/docs/spec/integration/README.md（两端联调清单）
├── data-model.md                 # 原 app/backend/docs/spec/data-model.md
├── deploy-on-phone.md、install-package.md
└── screenshots/                  # 原 app/backend/docs/screenshots（40 张 PNG；.mimosa/ 状态目录随迁，本就被忽略）
```

## 实施步骤

### 1. 预修复已知断链
`app/backend/docs/spec/changes.md:15` 的 `../../../../docs/spec/changes/007-….md`（解析到不存在的根 `docs/spec/`）改为 `../../../docs/spec/changes/007-….md`，使重写脚本能按正确旧目标解析。

### 2. `git mv` 搬迁（保留历史，约 75 个文件）
按上述映射整批 `git mv`。要点：
- adr/api 三个端的文件全部加 `web-`/`app-`/`backend-` 前缀（解决 0001×3、0002×3、menu.md×2 等撞名）；
- features、changes 按端入子目录，文件名除 changes 详情加端前缀外不变；
- `app/docs/spec/api/README.md`（纯指向型索引）不单独保留，其"商家 App 集成约定（草案）"节并入 `docs/api/README.md`。

### 3. 合并/新建 5 个索引
- `docs/README.md`（新建总索引）
- `docs/adr/README.md`（三合一；各 ADR 文件 H1 追加"（顾客端/商家端/后端）"消歧）
- `docs/api/README.md`（以后端版为基的三合一）
- `docs/changes/README.md`（新建统一登记入口）
- `docs/features/app/README.md`（并入原 `app/docs/spec/README.md` 的全局约定）

### 4. 链接与路径重写（写一次性 Python 脚本驱动，跑完删除）
脚本内置"旧仓库相对路径 → 新路径"完整映射，扫描 `docs/**/*.md`：
- **markdown 链接/图片 href**：按文件旧位置解析出旧目标 → 查映射 → 从新位置重算相对路径（锚点保留）。
- **正文路径字面量**（反斜杠引用如 `` `app/backend/docs/spec/api/` ``）：当前性质文档（PRD/索引/ADR/规格/接口/部署/联调）全部替换为新路径；**带日期的历史记录**（changes 三张表的旧行、changes/ 详情文档）保留原文，仅保证其 href 可用。
- 脚本输出所有无法解析的目标清单，逐一人工处理。

### 5. 仓库其余引用同步更新
- `README.md`（根）：L5、L32、仓库结构树（L37-73）、文档体系节（L75-84）、当前进展清单（L93-106）中的全部文档路径。
- `AGENTS.md`（未跟踪但为项目指令）：文档索引表全部行、L26 引用。
- `web/README.md`：L5-7 三组链接（`docs/spec/features/` → `../docs/features/web/` 等）。
- `app/backend/README.md`：L5-8、37、56、109 目录树、140 截图说明 → `../docs/…` 新路径。
- 代码引用：
  - `app/backend/tests/ui_test.py:15` 截图输出目录 → `Path(__file__).resolve().parents[3] / "docs" / "screenshots"`（仓库根），同步 L5 注释；
  - `app/backend/packaging/build.py:125` 过时文案 `backend/docs/deploy-on-phone.md` → `docs/deploy-on-phone.md`（顺带修正过时）；
  - `app/backend/data/local-tls/proxy.py:4`、`app/backend/static/merchant/style.css:2`、`app/backend/release/安装说明.txt:49` 注释/文案；
  - `web/lib/core/errors.dart:3`、`web/lib/core/config/app_config.dart:4`、`web/lib/core/mock/mock_adapter.dart:9` 文档注释 → `docs/api/…`。
- `.gitignore:40`：`app/backend/docs/screenshots/*.tmp` → `docs/screenshots/*.tmp`。

### 6. 按仓库惯例登记本次重组
在三端 changes 日志表各加一行（2026-11-06，文档目录统一合并至根 `docs/`，影响范围=全部文档索引与链接）。

## 不改动项
- 未跟踪的本地镜像 `backend/`（被 `.gitignore:56` 忽略）不动。
- changes 历史行、历史详情文档的正文路径保留原文（历史记录原则，与仓库 2026-11-04 目录重组登记的先例一致）。
- PRD 内容本身不改，只改链接/路径引用。

## 验证
1. 链接检查脚本：爬取 `docs/**/*.md` + 根/web/app/backend 各 README + AGENTS.md，解析全部相对 href 与图片，断言目标文件存在（排除 http、`/api/docs` Swagger、纯锚点）→ 目标 0 断链。
2. `git grep -n "web/docs\|app/docs\|app/backend/docs"` 残留清单逐条复核，仅允许出现在 changes 历史行中。
3. `python -m py_compile` 校验 ui_test.py、build.py、proxy.py；Dart 仅注释变更，不跑 analyze（说明原因）。
4. `git status`/`git diff --stat` 复核：纯重命名 + 预期编辑；`web/docs`、`app/docs`、`app/backend/docs` 目录清空删除。
5. 浏览器类测试（ui_test 等）需起服务，本次不执行，交付时说明。