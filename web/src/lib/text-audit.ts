export type AuditDomain = 'word' | 'meme'
export type RuleKind = 'join' | 'split' | 'merge' | 'exclude' | 'excludeMeme'
export type Rules = {joinedWords:string[];splitWords:Record<string,string[]>;mergedWords:Record<string,string>;excludedWords:string[];excludedMemes:string[]}
export type RuleRow = {kind:RuleKind;word:string;value:string}
export const ruleNames:Record<RuleKind,string> = {join:'合为一个词',split:'拆为多个词',merge:'不同写法归一',exclude:'排除词语',excludeMeme:'排除梗候选'}
export function ruleDomain(row:RuleRow):AuditDomain{return row.kind==='excludeMeme'?'meme':'word'}

export function splitParts(value:string):string[]{return value.trim().split(/[\s,，、|]+/u).filter(Boolean)}
export function ruleRows(rules:Rules):RuleRow[]{return [
  ...rules.joinedWords.map(word=>({kind:'join' as const,word,value:''})),
  ...Object.entries(rules.splitWords).map(([word,parts])=>({kind:'split' as const,word,value:parts.join(' / ')})),
  ...Object.entries(rules.mergedWords).map(([word,value])=>({kind:'merge' as const,word,value})),
  ...rules.excludedWords.map(word=>({kind:'exclude' as const,word,value:''})),
  ...rules.excludedMemes.map(word=>({kind:'excludeMeme' as const,word,value:''})),
]}
export function parseRule(row:RuleRow):RuleRow{
  const word=row.word.trim(),value=row.value.trim()
  if(!word)throw new Error('请填写要处理的词语或连续原文。')
  if(Array.from(word).length>(row.kind==='excludeMeme'?1000:120)||Array.from(value).length>120&&row.kind==='merge')throw new Error(row.kind==='excludeMeme'?'表达候选最多 1000 个字符。':'词语最多 120 个字符。')
  if(row.kind==='split'){
    const parts=splitParts(value.replaceAll('/', ' '))
    if(parts.length<2)throw new Error('请用空格、逗号或 / 分隔至少两个词。')
    if(parts.join('')!==word)throw new Error('拆分后的词拼接起来必须与原词完全一致；要把次数计到另一种写法，请选择“和另一个词合计”。')
    return {kind:row.kind,word,value:parts.join(' / ')}
  }
  if(row.kind==='merge'&&(!value||word===value))throw new Error('请填写要计入的另一个词。')
  return {kind:row.kind,word,value:row.kind==='merge'?value:''}
}
export function rulesFromRows(rows:RuleRow[]):Rules{
  const rules:Rules={joinedWords:[],splitWords:{},mergedWords:{},excludedWords:[],excludedMemes:[]},seen=new Set<string>()
  for(const source of rows){
    const row=parseRule(source),key=row.kind+'\0'+row.word
    if(seen.has(key))throw new Error('同一种规则中“'+row.word+'”重复，请合并或撤销其中一条。')
    seen.add(key)
    if(row.kind==='join')rules.joinedWords.push(row.word)
    if(row.kind==='split')rules.splitWords[row.word]=splitParts(row.value.replaceAll('/', ' '))
    if(row.kind==='merge')rules.mergedWords[row.word]=row.value
    if(row.kind==='exclude')rules.excludedWords.push(row.word)
    if(row.kind==='excludeMeme')rules.excludedMemes.push(row.word)
  }
  for(const word of rules.joinedWords)if(rules.splitWords[word])throw new Error('“'+word+'”同时设置了合词和拆词，请保留一种。')
  const aliases=new Set(Object.keys(rules.mergedWords))
  if(Object.values(rules.mergedWords).some(word=>aliases.has(word)))throw new Error('不能链式或循环归一，请把每个原写法直接指向最终统一写法。')
  for(const word of [...rules.joinedWords,...Object.keys(rules.splitWords)])if(aliases.has(word))throw new Error('“'+word+'”设置了合词或拆词，同时又作为归一的原写法，请保留一种处理。')
  if([rules.joinedWords,rules.excludedWords,rules.excludedMemes,Object.keys(rules.splitWords),Object.keys(rules.mergedWords)].some(rows=>rows.length>10000))throw new Error('每种规则最多 10000 条。')
  return rules
}
export function rulesKey(rules:Rules):string{
  return JSON.stringify({joinedWords:[...rules.joinedWords].sort(),excludedWords:[...rules.excludedWords].sort(),excludedMemes:[...rules.excludedMemes].sort(),
    splitWords:Object.entries(rules.splitWords).sort(([a],[b])=>a.localeCompare(b)),mergedWords:Object.entries(rules.mergedWords).sort(([a],[b])=>a.localeCompare(b))})
}
// Ranges use Python/Unicode code points, so emoji before a match must not shift highlighting.
export function highlighted(text:string,ranges:number[][]=[]):{text:string;match:boolean}[]{
  const chars=Array.from(text),active=chars.map((_,i)=>ranges.some(([a,b])=>i>=Number(a)&&i<Number(b)))
  const result:{text:string;match:boolean}[]=[]
  chars.forEach((char,i)=>{const last=result[result.length-1];if(last&&last.match===active[i])last.text+=char;else result.push({text:char,match:!!active[i]})})
  return result
}
