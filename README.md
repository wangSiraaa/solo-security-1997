# Service Grant Map

本地的虚构服务权限清单。程序解析一份 JSON 快照，列出服务及负责组，或查询一个服务从直接角色和角色引用取得的权限。程序不接触任何外部服务。

运行需 Python 3.10 或更新版本，仅用标准库。

```sh
python3 -m grantmap examples/grants.json services
python3 -m grantmap examples/grants.json effective notifier
```

`revision` 是这份清单的版本标记。服务记录有 `name`、`owner` 和角色数组；角色的 `includes` 指向其它角色，`permissions` 列出 `scope`、`operation`。作用域名称和操作均是字面标识，程序不会调用这些操作。两条角色路径带来同一个权限时，查询只输出一个权限，列出所有直接定义它的角色。重复名称、缺少引用及具体查询可达的角色环都报错。

## 权限变更业务

角色引用变了不等于实权变了：一个服务可沿两条边得到同一项权。新增的提案台因此**只比对新旧两份解析结果**，不比对边。

```sh
python3 -m grantmap examples/grants.json review examples/proposal-workshop-4.json
python3 -m grantmap examples/grants.json review examples/proposal-duplicate-edge.json
```

`review` 输出：

- `increments`：实权升降，每条带服务、负责组（owner）、责任资料域（scope）、操作与来源角色；
- `canceled`：边有改动但解析出的权限集合不变——新增边只覆盖一项现存权限，新增手续取消，没有可批准的内容；
- `groups`：按不可分调用契约切出的最小批准组。契约里声明「必须同时具备」的能力并成一个 `indivisible` 组，其余每项权自成一组；
- `contracts`：原申请里的不可分调用契约。

## 签认、客户端与上线岗

上线岗另外掌握当前角色图、资料域签认台账和实际前来客户端的登记，状态放在第三份 JSON 里：

```sh
python3 -m grantmap examples/grants.json groups  examples/proposal-workshop-4.json examples/release-state.json
python3 -m grantmap examples/grants.json plan    examples/proposal-workshop-4.json examples/release-state.json
python3 -m grantmap examples/grants.json boundary examples/proposal-workshop-4.json examples/release-state-applied.json terminal-7
```

三种客户端通道，规则各自独立：

- **普通服务（standard）**：在唯一的现行入口合并角色，同一组只真办一次；
- **叠加终端（overlay）**：新终端各有可单独发放的槽，按组逐次取得已批范围，后连上的终端不推迟已备妥的一端；槽不能发在旧静态机上，未登记到场的终端不能配对；
- **静态旧机（static）**：只读冻结的整包，无权接叠加层；班组共用的包只能在同一场地开窗时整包替换，且该服务所有组必须全部到齐，部分批准的不可分协议无法早试。只有工程上具备成组启用边界（`group_enforcement`）的客户才能履行不可分调用契约。

其它硬规则：

- 没有被应用的提案不产生任何权限，`boundary` 与试办读写都只认真正办成的组；
- 登记员可以内部核准一个小组，但不能让静态包使用者提前读到新内容，内部核准不开窗、不发权；
- 资料域签认可撤回，撤回后该域触及的组全部 `blocked`，上线岗不得再发布；已经持有的槽与整包是办成的事实，不被追溯改写；
- 甲域读、乙域写分别批准时，`waiting_on` 记录已开了哪项、谁还在等。

## 固定部署演示与测试

`walkthrough` 把题面的一次部署逐步跑完（普通服务增一项甲域读、叠加终端逐槽发放、静态机下一窗整包更新、重复边取消、签认撤回）：

```sh
python3 -m grantmap.walkthrough
python3 -m unittest discover -s tests
```
