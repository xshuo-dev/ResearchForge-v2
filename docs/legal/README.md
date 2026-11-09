# Legal documents (drafts)

**Everything in this directory is a DRAFT and must not be published or relied on.**

| file | what it is | state |
| --- | --- | --- |
| `TERMS_OF_SERVICE.md` | 用户协议草案 | DRAFT — HUMAN REVIEW REQUIRED |
| `PRIVACY_POLICY.md` | 隐私政策草案 | DRAFT — HUMAN REVIEW REQUIRED |
| `DATA_DELETION_POLICY.md` | 数据删除规则草案 | DRAFT — HUMAN REVIEW REQUIRED |
| `AI_USAGE_POLICY.md` | AI 使用规范草案 | DRAFT — HUMAN REVIEW REQUIRED |
| `COMPLIANCE_CHECKLIST.md` | 经营主体/支付/备案/生成式 AI 核查清单 | DRAFT — HUMAN REVIEW REQUIRED |

## Why these exist

Task D of the release-readiness work asked for drafts plus a checklist of what a business must hold
before selling or publicly distributing the product. They describe **the code's actual behaviour**
(session lifetime, retention windows, what deletion really does) because a privacy policy that
disagrees with the implementation is worse than none.

## Rules for editing

1. Do not remove a `HUMAN REVIEW REQUIRED` marker unless a named reviewer signed off in the same commit.
2. Do not change a number (retention, session length, `KEEP_DAYS`) without changing the code or the
   deployment config that produces it; `tests/test_compliance_docs.py` checks a few of these couplings.
3. Never claim a capability here that is marked unimplemented in
   `docs/execution/P7-F-product-matrix.md`.
4. Real payments stay disabled until the owner approves them: the code refuses live providers, and
   `COMPLIANCE_CHECKLIST.md` §2 remains unchecked.

## What is deliberately absent

No effective date, no company name, no contact address, no jurisdiction clause and no acceptance
mechanism are filled in — those are the owner's decisions, and inventing them would create a document
that looks binding but is not.
