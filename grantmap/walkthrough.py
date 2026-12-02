"""Fixed one-deployment walkthrough: drive every rule in the brief once.

Run with::

    python3 -m grantmap.walkthrough

The script is an executable specification. It starts from workshop-3, opens
proposal workshop-4, splits the indivisible approval groups, applies exactly
what the current shift may apply, proves what the three client channels can
and cannot do, then replays the cancellation and sign-off withdrawal cases.
"""

from pathlib import Path

from .approvals import GroupState
from .clients import Client, ClientKind, Registry, Window
from .inventory import Permission, load
from .approvals import SignOffLedger
from .proposal import load_proposal
from .release import ReleasePost, ReleaseRefused

ROOT = Path(__file__).resolve().parent.parent
ALPHA_READ = Permission('alpha-catalog', 'read')
BETA_SUBMIT = Permission('beta-ledger', 'submit')


def section(title: str) -> None:
    print(f'\n=== {title} ===')


def show_boundary(post: ReleasePost, client_id: str) -> None:
    boundary = post.boundary(client_id)
    if not boundary:
        print(f'  {client_id}: (no effective new permission)')
        return
    for permission, sources in sorted(boundary.items(), key=lambda kv: kv[0].scope):
        print(f'  {client_id}: {permission.scope}:{permission.operation} <- {", ".join(sources)}')


def expect_refusal(label: str, call) -> None:
    try:
        call()
    except (ReleaseRefused, ValueError) as error:
        print(f'  refused as expected [{label}]: {error}')
    else:  # pragma: no cover - walkthrough is also a test fixture
        raise AssertionError(f'{label} should have been refused')


def main() -> None:
    base = load(ROOT / 'examples' / 'grants.json')
    review = load_proposal(base, ROOT / 'examples' / 'proposal-workshop-4.json')

    section('1. 提案台：比的是两份解析结果，不是边')
    for item in review.increments:
        arrow = '+' if item.kind == 'grant' else '-'
        print(f'  {arrow} {item.service} ({item.owner}) '
              f'{item.permission.scope}:{item.permission.operation} '
              f'sources={list(item.candidate_sources or item.base_sources)}')
    print(f'  最小批准组 {len(review.groups)} 个:')
    for group in review.groups:
        perms = ', '.join(f'{p.scope}:{p.operation}' for p in group.permissions)
        print(f'    {group.group_id}: [{perms}] indivisible={group.indivisible} '
              f'domains={list(group.scopes)}')

    section('2. 边覆盖现存权限：新增手续必须取消')
    dup = load_proposal(base, ROOT / 'examples' / 'proposal-duplicate-edge.json')
    print(f'  实增权限数: {len(dup.increments)}; 取消行:')
    for line in dup.canceled:
        print(f'    {line.service}: {line.reason}')

    ledger = SignOffLedger(signed={'alpha-catalog': 'domain steward signed before this shift'})
    registry = Registry([
        Client('assembler-entry', ClientKind.STANDARD, 'assembler', 'north-hall'),
        Client('terminal-7', ClientKind.OVERLAY, 'dock-kiosk', 'north-gate'),
        Client('terminal-8', ClientKind.OVERLAY, 'dock-kiosk', 'north-gate', present=False),
        Client('vault-machine', ClientKind.STATIC, 'vault-console', 'vault'),
        Client('legacy-board', ClientKind.STATIC, 'vault-console', 'north-hall',
               group_enforcement=False),
    ], windows=[
        Window('north-hall', False), Window('north-gate', False), Window('vault', False),
    ])
    post = ReleasePost(base, review, _candidate(), ledger, registry)

    section('3. 组状态：alpha 已签，beta 还在等')
    for group in review.groups:
        print(f'  {group.group_id}: {post.ledger.state(group).value} '
              f'missing={list(post.ledger.missing(group))}')

    section('4. 提案不是批准：未应用前，新权一律不在边界内')
    show_boundary(post, 'assembler-entry')
    trial = post.trial('assembler-entry', ALPHA_READ)
    print(f'  试办 alpha 读: allowed={trial.allowed} ({trial.reason})')

    section('5. 普通服务：同一入口真办一次已同意的 alpha 读')
    print(f'  apply -> {post.apply("assembler-entry", "assembler-g1")}')
    show_boundary(post, 'assembler-entry')
    trial = post.trial('assembler-entry', ALPHA_READ)
    print(f'  新来本地服务试办读: allowed={trial.allowed}')
    trial = post.trial('assembler-entry', BETA_SUBMIT)
    print(f'  试办乙域提交（从未申请到该服务）: allowed={trial.allowed}')
    expect_refusal('重复应用同一组', lambda: post.apply('assembler-entry', 'assembler-g1'))

    section('6. 新叠加终端：甲读与还在等的乙写无关，逐槽发放')
    print(f'  apply -> {post.apply("terminal-7", "dock-kiosk-g1")}')
    show_boundary(post, 'terminal-7')
    print(f'  terminal-7 已发槽: {list(registry.issued_slots("terminal-7"))}')
    waiting = post.waiting_on('terminal-7')
    print(f'  仍在等待的组及能力: {waiting}')
    expect_refusal('乙写未签，部分组不得早试',
                   lambda: post.apply('terminal-7', 'dock-kiosk-g2'))
    expect_refusal('未到终端不能配对发槽',
                   lambda: post.apply('terminal-8', 'dock-kiosk-g1'))
    expect_refusal('旧静态机无权接叠加层',
                   lambda: registry.issue_slot(registry.get('vault-machine'), 'x'))

    section('7. 只解静态包的机器：不可拆的一组，窗关且二域未齐')
    expect_refusal('当班静态窗未开放',
                   lambda: post.apply('vault-machine', 'vault-console-g1'))
    registry.open_window('vault')
    expect_refusal('窗已开但乙域未签，仍不能半包上线',
                   lambda: post.apply('vault-machine', 'vault-console-g1'))
    print('  登记员内部核准该组（口头/内部核准不改变静态边界）:')
    post.endorse('vault-console-g1', 'registrar internal note')
    show_boundary(post, 'vault-machine')
    ledger.sign('beta-ledger', 'steward signature arrives before next window')
    print('  乙域签认到齐，下一窗整包一次更新:')
    print(f'  apply -> {post.apply("vault-machine", "vault-console-g1")}')
    show_boundary(post, 'vault-machine')
    registry.close_window('vault')

    section('8. 没有成组启用边界的客户，不能履行不可分契约')
    registry.open_window('north-hall')
    expect_refusal('legacy-board 缺成组启用边界',
                   lambda: post.apply('legacy-board', 'vault-console-g1'))
    registry.close_window('north-hall')

    section('9. 撤回资料域签认：上线岗不得再发布')
    ledger.withdraw('alpha-catalog', 'steward withdraws during review')
    blocked = [line for line in post.plan() if line.state is GroupState.BLOCKED]
    for line in blocked:
        print(f'  blocked: {line.client_id} {line.group_id} blockers={list(line.blockers)}')
    expect_refusal('撤回后新应用一律拒绝',
                   lambda: post.apply('terminal-8', 'dock-kiosk-g1'))
    print('  已持有的槽与整包不被追溯剥夺（边界只反映已办成的事实）:')
    show_boundary(post, 'terminal-7')
    show_boundary(post, 'vault-machine')

    section('10. 上线计划总览（当前时刻）')
    for line in post.plan():
        print(f'  {line.client_id:<16} {line.group_id:<18} {line.state.value:<8} '
              f'{line.action} blockers={list(line.blockers)}')


def _candidate():
    from .inventory import load_dict
    import json
    raw = json.loads((ROOT / 'examples' / 'proposal-workshop-4.json').read_text(encoding='utf-8'))
    return load_dict(raw['candidate'])


if __name__ == '__main__':
    main()
