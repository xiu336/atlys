"""Public model opinions and evidence, with freshness gates before submission."""
from copy import deepcopy

STAGES={'plan','context','comparison','self_review','revision'}
FIELDS={'stage','opinion','reasons','evidence_ids','unknowns','next_step'}


class DecisionNotebook:
    def __init__(self,products,record_ids):
        self.products=set(products)
        self.record_ids=set(record_ids)
        self.steps=[]
        self._version=0
        self._comparison=None
        self._review=None

    def invalidate_assessment(self):
        self._version+=1
        self._comparison=None
        self._review=None

    def _last(self,stage,attempt=None):
        return next((i for i in range(len(self.steps)-1,-1,-1) if self.steps[i]['stage']==stage and (attempt is None or self.steps[i]['attempt']==attempt)),None)

    @staticmethod
    def _text(value,limit,label):
        if not isinstance(value,str) or not 1<=len(value.strip())<=limit:
            raise ValueError(f'{label}须为 1–{limit} 字的具体文字。')
        return value.strip()

    def record(self,arguments,inspected,evaluated,attempt):
        if not isinstance(arguments,dict) or set(arguments)!=FIELDS:
            raise ValueError('阶段意见须包含 stage、opinion、reasons、evidence_ids、unknowns 和 next_step。')
        stage=arguments['stage']
        if not isinstance(stage,str) or stage not in STAGES:
            raise ValueError('请选择有效的阶段意见类型。')
        if type(attempt) is not int or attempt not in (1,2):
            raise ValueError('意见稿次无效。')
        opinion=self._text(arguments['opinion'],800,'本步意见')
        next_step=self._text(arguments['next_step'],300,'下一步')
        reasons=arguments['reasons'];unknowns=arguments['unknowns'];evidence=arguments['evidence_ids']
        if not isinstance(reasons,list) or not 1<=len(reasons)<=6:
            raise ValueError('每步意见需要 1–6 条具体依据。')
        reasons=[self._text(value,300,'意见依据') for value in reasons]
        if not isinstance(unknowns,list) or len(unknowns)>6:
            raise ValueError('待确认事项最多 6 条。')
        unknowns=[self._text(value,200,'待确认事项') for value in unknowns]
        allowed=set(inspected)|(self.record_ids if stage in ('plan','context') else set())
        if not isinstance(evidence,list) or len(evidence)>12 or not all(isinstance(pid,str) and pid in self.products and pid in allowed for pid in evidence):
            raise ValueError('意见证据只能引用已读取的记录或本阶段已查验的商品。')
        plan=self._last('plan');context=self._last('context')
        if stage!='plan' and plan is None:
            raise ValueError('请先记录针对本次需求的 plan。')
        if stage in ('comparison','self_review','revision') and (context is None or context<plan):
            raise ValueError('请先根据当前计划形成 context 记录洞察。')
        if stage=='comparison' and not isinstance(evaluated,dict):
            raise ValueError('请先检查候选，再形成比较意见。')
        if stage=='self_review':
            if self._comparison is None or self._comparison[0]!=self._version:
                raise ValueError('请先根据最新资料更新 comparison，再自我复核。')
            if attempt==2 and self._last('revision',2) is None:
                raise ValueError('质检退回后先记录 revision 的具体改动，再自我复核。')
        if stage=='revision' and attempt!=2:
            raise ValueError('只有收到质检退回后才能记录 revision。')
        note={'stage':stage,'opinion':opinion,'reasons':reasons,'evidence_ids':list(dict.fromkeys(evidence)),'unknowns':unknowns,'next_step':next_step,'attempt':attempt}
        self.steps.append(note)
        index=len(self.steps)-1
        if stage=='comparison':self._comparison=(self._version,index);self._review=None
        if stage=='self_review':self._review=(self._version,index,attempt)
        if stage=='revision':self._review=None
        return deepcopy(note)

    def require_ready(self,attempt):
        if self._last('plan') is None or self._last('context') is None:
            raise ValueError('提交前需完成计划和记录洞察。')
        if self._comparison is None or self._comparison[0]!=self._version:
            raise ValueError('资料发生变化，提交前需更新方案比较。')
        if self._review is None or self._review[0]!=self._version or self._review[2]!=attempt:
            raise ValueError('提交前需根据最新比较完成本稿 self_review。')
        if attempt==2:
            revision=self._last('revision',2)
            if revision is None or self._review[1]<=revision:
                raise ValueError('修订稿需解释改动，并在 revision 后重新自我复核。')
