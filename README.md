# vault-mcp-server

把你自己的 Markdown 知识库变成 MCP 服务，让 Claude Code、WorkBuddy、Cursor、Cline 等支持 MCP 的 Agent 直接检索和阅读。

**代码公开、数据私有**：本仓库只有服务代码，你的笔记永远留在自己的电脑或自己的 GitHub 私有仓库里，不需要买服务器、不需要公网部署、不需要向量数据库。

- 两种数据源：**本地文件夹直读**，或**配自己的 GitHub 仓库自动拉取 + 本地缓存 + 增量同步**
- 三个工具：`search_notes`（关键词 + 标签 + 双链检索）、`read_note`（读单篇）、`list_notes`（列目录）
- 本地 stdio 模式运行，由 Agent 按需拉起进程，不常驻、不开放端口

---

## 一、前置条件

| 项目 | 要求 |
| --- | --- |
| Python | **3.10 及以上**（在终端运行 `python --version` 确认） |
| pip | Python 自带（运行 `python -m pip --version` 确认） |
| git | 安装方式一需要（能访问 `github.com`）；方式二不需要 |
| MCP 客户端 | WorkBuddy / Claude Code / Cursor / Cline 等任意支持 stdio MCP 的 Agent |
| 知识库 | 一堆 `.md` 文件（本地文件夹，或存在自己的 GitHub 仓库里；支持私有仓库） |

> 不需要：云服务器、域名、数据库、向量库、API 账号。

---

## 二、安装（二选一）

### 方式一：一行命令从 GitHub 安装（推荐）

```bash
pip install git+https://github.com/xoitao/vault-mcp-server.git
```

如果 `pip` 对应多个 Python 版本，建议写全：

```bash
python -m pip install git+https://github.com/xoitao/vault-mcp-server.git
```

### 方式二：不用 git，下载压缩包安装

1. 打开 <https://github.com/xoitao/vault-mcp-server>，点绿色 **Code** → **Download ZIP**
2. 解压到一个固定目录（不要放在会随时清理的临时目录）
3. 在该目录打开终端，运行：

```bash
python -m pip install .
```

### 验证安装

```bash
vault-mcp --check --vault-path "C:\path\to\your\notes"
```

`--check` 是直接指定本地知识库目录做自检，不需要先配环境变量。**注意**：在 Agent 客户端 MCP 表单里填的环境变量只作用于那个客户端，不会写进系统环境，所以新开终端直接敲 `vault-mcp --check` 仍会提示未配置；想用环境变量自检，需在当前终端临时设置（cmd：`set VAULT_PATH=...`，PowerShell：`$env:VAULT_PATH="..."`）。

> **Windows 提示「'vault-mcp' 不是内部或外部命令」**：说明 Python 的 `Scripts` 目录不在 PATH 里。先找到它（常见如 `C:\Users\你的用户名\AppData\Local\Programs\Python\Python313\Scripts` 或 `D:\work\Python\Python313\Scripts`），临时验证可在当前终端执行：
> ```powershell
> set PATH=%PATH%;你的Scripts目录路径
> ```
> 永久生效：系统设置 → 环境变量 → 用户变量 `Path` → 新增该目录，然后**重启 Agent 客户端**。另一条路是在 MCP 配置里直接写 Python 完整路径：`"command": "C:\\...\\python.exe", "args": ["-m", "vault_mcp.server"]`（包已装好，任意目录都能这样启动）。

---

## 三、配置数据源（二选一）

### 模式 A：本地文件夹直读（最简单，推荐自用）

什么都不用准备，只要知道知识库文件夹的路径。配置项只有一个：

| 环境变量 | 值 |
| --- | --- |
| `VAULT_PATH` | 你的 Markdown 文件夹绝对路径，如 `C:\Users\yourname\notes` |

优点：毫秒级读取、完全离线、不需要 token。

### 模式 B：自己的 GitHub 知识库（换电脑也能用）

适合笔记已经存在 GitHub 私有仓库、或希望多台设备共用同一份知识库的情况。

1. 生成只读 token：GitHub → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → Generate new token
   - Repository access：只勾选你的知识库仓库
   - Permissions：只给 **Contents → Read**
   - 生成后复制 `github_pat_...` 或 `ghp_...`（只显示一次）
2. 填两个环境变量：

| 环境变量 | 值 |
| --- | --- |
| `GITHUB_REPO` | `你的用户名/仓库名`，如 `yourname/your-knowledge-base` |
| `GITHUB_TOKEN` | 上面生成的只读 token（**私有仓库必填；公开仓库可不填**） |

可选变量：

| 环境变量 | 默认 | 说明 |
| --- | --- | --- |
| `GITHUB_BRANCH` | 仓库默认分支 | 指定分支时填 |
| `VAULT_MCP_SYNC_TTL` | `300` | 增量同步间隔（秒），`0` 表示每次调用都检查远端 |
| `VAULT_DIR` | Windows 有 D 盘时 `D:\vault-mcp`，否则 `~\vault-mcp` | 远程知识库的本地存放根目录，每个仓库单独建一个以仓库名命名的子目录 |
| `VAULT_MCP_EXCLUDE` | 空 | 不想让 Agent 读到的路径前缀，逗号分隔 |

**拉取机制**：首次运行通过 GitHub API 把仓库里所有 `.md` 拉到本机存放目录；之后每次同步先比对远端文件 SHA，**只下载改动过的文件**；检索一律读本地文件，所以不会每次提问都打 API、不吃速率限制、断网也能搜。缓存坏了直接删对应仓库目录，下次会自动重建。

**指定存放位置（三种方式，优先级从高到低）**：

1. 启动参数 `--vault-dir`：在 MCP 配置的 `args` 里加 `"--vault-dir", "D:\\我的知识库缓存"`
2. 环境变量 `VAULT_DIR`：在 `env` 里加 `"VAULT_DIR": "D:\\我的知识库缓存"`
3. 都不填走默认：Windows 有 D 盘 → `D:\vault-mcp\`，其他系统 → `~\vault-mcp\`

实际每个仓库会落在 `<存放根目录>\<仓库名>\`，例如默认配置下 `xoitao/personal-knowledge-base` 落在 `D:\vault-mcp\personal-knowledge-base\`（内含 `files\` 和 `manifest.json`）。

> 两个模式的环境变量都填时，**`VAULT_PATH` 优先**（本地直读更快）。

### 命令行自检

```bash
vault-mcp --check --vault-path "C:\path\to\your\notes"  # 本地模式自检（推荐，免配环境变量）
vault-mcp --check            # 按 VAULT_PATH / GITHUB_REPO 环境变量自检
vault-mcp --sync             # GitHub 模式下强制增量同步一次
vault-mcp --check --vault-dir "D:\vault-mcp"   # 指定 GitHub 模式的本地存放位置
```

---

## 四、接入 Agent

### 方式一：直接写 JSON 配置

在 Agent 的 MCP 配置文件中加入（WorkBuddy 的「新的 MCP 服务器 → JSON」、Claude Code 的 `mcpServers`、Cursor 的 MCP 配置都适用）：

**本地文件夹模式：**

```json
{
  "mcpServers": {
    "vault": {
      "type": "stdio",
      "command": "vault-mcp",
      "args": [],
      "env": {
        "VAULT_PATH": "C:\\Users\\yourname\\notes"
      }
    }
  }
}
```

**GitHub 知识库模式（默认存到 `D:\vault-mcp\<仓库名>`）：**

```json
{
  "mcpServers": {
    "vault": {
      "type": "stdio",
      "command": "vault-mcp",
      "args": [],
      "env": {
        "GITHUB_REPO": "yourname/your-knowledge-base",
        "GITHUB_TOKEN": "你的只读token"
      }
    }
  }
}
```

**想自定义存放位置**，在 `args` 里加 `--vault-dir`：

```json
{
  "mcpServers": {
    "vault": {
      "type": "stdio",
      "command": "vault-mcp",
      "args": ["--vault-dir", "D:\\我的知识库缓存"],
      "env": {
        "GITHUB_REPO": "yourname/your-knowledge-base",
        "GITHUB_TOKEN": "你的只读token"
      }
    }
  }
}
```

（也可以在 `env` 里改用 `"VAULT_DIR": "D:\\我的知识库缓存"`，效果相同。）

> ⚠️ **Windows 路径注意**：JSON 里的反斜杠要写成双份（`\\`），例如 `C:\\Users\\yourname\\notes`；也可以直接写正斜杠 `C:/Users/yourname/notes`。

### 方式二：WorkBuddy 表单填写

新建 MCP 服务器时：
- **名称**：任意，如 `个人知识库`
- **运行方式**：`命令`
- **命令**：`vault-mcp`
- **环境变量**：点「+ 添加」，按上面表格填 `VAULT_PATH`，或 `GITHUB_REPO` + `GITHUB_TOKEN`
- **同步到其他电脑**：本地模式请**关闭**（路径只在本机有效）；GitHub 模式可开启

添加成功后，服务器下应显示 **3 个工具**，Agent 就能在对话里调用它们了。

---

## 五、提供的三个工具

| 工具 | 参数 | 作用 |
| --- | --- | --- |
| `search_notes` | `query`（关键词，空格分隔多词按 AND 匹配）、`limit`（默认 10） | 在标题、标签、双链和正文中搜索，返回路径、标题、匹配分和片段 |
| `read_note` | `path`（知识库内的相对路径） | 读取单篇 Markdown 全文 |
| `list_notes` | `prefix`（可选路径前缀） | 列出所有笔记路径 |

检索采用关键词 + frontmatter 标签 + 双链权重打分，不依赖向量库——对个人笔记里的大量精确数字（日期、重量、金额）比纯语义检索更准。

---

## 六、安全提醒

- **不要把 token 写进公开配置、聊天记录或本仓库**；token 只放在本机 Agent 配置或 `.env` 里（`.env` 已被 `.gitignore` 忽略）
- token 务必只给**单个仓库的 Contents: Read** 权限，泄露了随时在 GitHub 撤销重发
- 笔记里有密码、财务、体检等敏感内容时，可用 `VAULT_MCP_EXCLUDE` 按路径排除，例如：
  ```json
  "VAULT_MCP_EXCLUDE": "私密/,20-Areas 领域/生活/账号与密码.md"
  ```
- 想清空本机缓存（GitHub 模式）：删除 `VAULT_DIR`（默认 `D:\vault-mcp\`）下对应仓库的目录即可

---

## 七、常见排查

| 现象 | 原因与处理 |
| --- | --- |
| `vault-mcp` 提示找不到命令 | Python `Scripts` 目录不在 PATH，见第二节末尾；或改用完整 Python 路径启动 |
| MCP 显示 0 个工具 / 启动失败 | 先终端跑 `vault-mcp --check`，确认配置与笔记数正常；再重启 Agent 客户端 |
| `--check` 报 `No knowledge base configured` / `Configure VAULT_PATH...` | 终端里没设环境变量（Agent 表单里的 env 不作用于终端）；用 `vault-mcp --check --vault-path "库路径"` 直接自检，或在当前终端设置 `VAULT_PATH` |
| GitHub 模式报 401 | token 无效或已撤销，重新生成只读 PAT |
| GitHub 模式报 404 | `GITHUB_REPO` 拼写错误、token 没被授权访问该私有仓库 |
| 搜不到某篇笔记 | 确认它是 `.md` 文件、不在 `VAULT_MCP_EXCLUDE` 里；GitHub 模式可跑 `vault-mcp --sync` 刷新缓存 |

---

## 八、升级与卸载

```bash
python -m pip install --upgrade git+https://github.com/xoitao/vault-mcp-server.git
python -m pip uninstall vault-mcp-server
```

升级后重启 Agent 客户端即可生效。

---

## License

MIT
