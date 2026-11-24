export type AuditDomain = 'word' | 'meme'
export type RuleKind = 'join' | 'split' | 'merge' | 'exclude' | 'excludeMeme' | 'mergeMeme' | 'splitMeme' | 'addMeme'
export type Rules = {joinedWords:string[];splitWords:Record<string,string[]>;mergedWords:Record<string,string>;excludedWords:string[];excludedMemes:string[];mergedMemes?:Record<string,string>;splitMemes?:Record<string,string[]>;addedMemes?:string[]}
export type RuleRow = {kind:RuleKind;word:string;value:string}
export const ruleNames:Record<RuleKind,string> = {join:'按一个词统计',split:'拆为多个词',merge:'合并词语',exclude:'移出统计',excludeMeme:'移出统计',mergeMeme:'合并表达',splitMeme:'拆出表达写法',addMeme:'自定义表达'}
export function ruleDomain(row:RuleRow):AuditDomain{return row.kind.endsWith('Meme')?'meme':'word'}
export function expressionForms(value:string):string[]{return JSON.parse(value) as string[]}
export function ruleValueLabel(row:RuleRow):string{
  return row.kind==='splitMeme' ? expressionForms(row.value).join('、') : row.value
}

export function splitParts(value:string):string[]{return value.trim().split(/[\s,，、|]+/u).filter(Boolean)}
export function ruleRows(rules:Rules):RuleRow[]{return [
  ...rules.joinedWords.map(word=>({kind:'join' as const,word,value:''})),
  ...Object.entries(rules.splitWords).map(([word,parts])=>({kind:'split' as const,word,value:parts.join(' / ')})),
  ...Object.entries(rules.mergedWords).map(([word,value])=>({kind:'merge' as const,word,value})),
  ...rules.excludedWords.map(word=>({kind:'exclude' as const,word,value:''})),
  ...rules.excludedMemes.map(word=>({kind:'excludeMeme' as const,word,value:''})),
  ...(rules.addedMemes||[]).map(word=>({kind:'addMeme' as const,word,value:''})),
  ...Object.entries(rules.mergedMemes||{}).map(([word,value])=>({kind:'mergeMeme' as const,word,value})),
  ...Object.entries(rules.splitMemes||{}).map(([word,forms])=>({kind:'splitMeme' as const,word,value:JSON.stringify(forms)})),
]}
export function parseRule(row:RuleRow):RuleRow{
  const word=row.word.trim(),value=row.value.trim()
  if(!word)throw new Error('请填写要处理的词语或连续原文。')
  const expression=ruleDomain(row)==='meme',limit=expression?1000:120
  if(Array.from(word).length>limit||(['merge','mergeMeme'].includes(row.kind)&&Array.from(value).length>limit))throw new Error(expression?'表达最多 1000 个字符。':'词语最多 120 个字符。')
  if(row.kind==='addMeme'&&/^\p{Decimal_Number}+$/u.test(word))throw new Error('请输入包含非数字字符的表达。')
  if(row.kind==='split'){
    const parts=splitParts(value.replaceAll('/', ' '))
    if(parts.length<2)throw new Error('请用空格、逗号或 / 分隔至少两个词。')
    if(parts.join('')!==word)throw new Error('拆分后的词拼接起来必须与原词完全一致。')
    return {kind:row.kind,word,value:parts.join(' / ')}
  }
  if(row.kind==='splitMeme'){
    const forms=[...new Set(expressionForms(value))].sort()
    if(!forms.length||forms.some(form=>!form||form===word||Array.from(form).length>limit||/^\p{Decimal_Number}+$/u.test(form)))throw new Error('请选择需要独立统计的写法。')
    return {kind:row.kind,word,value:JSON.stringify(forms)}
  }
  if(['merge','mergeMeme'].includes(row.kind)&&(!value||word===value))throw new Error('请选择不同的条目作为合并目标。')
  return {kind:row.kind,word,value:['merge','mergeMeme'].includes(row.kind)?value:''}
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
    if(row.kind==='addMeme')(rules.addedMemes??=[]).push(row.word)
    if(row.kind==='mergeMeme')(rules.mergedMemes??=Object.create(null))[row.word]=row.value
    if(row.kind==='splitMeme')(rules.splitMemes??=Object.create(null))[row.word]=expressionForms(row.value)
  }
  for(const word of rules.joinedWords)if(rules.splitWords[word])throw new Error('“'+word+'”同时设置了合词和拆词，请保留一种。')
  const aliases=new Set(Object.keys(rules.mergedWords))
  if(Object.values(rules.mergedWords).some(word=>aliases.has(word)))throw new Error('不能链式或循环归一，请把每个原写法直接指向最终统一写法。')
  for(const word of [...rules.joinedWords,...Object.keys(rules.splitWords)])if(aliases.has(word))throw new Error('“'+word+'”设置了合词或拆词，同时又作为归一的原写法，请保留一种处理。')
  const merged=rules.mergedMemes||{},splits=rules.splitMemes||{},targets=new Set(Object.values(merged)),detached=new Set<string>()
  if(Object.keys(merged).some(word=>targets.has(word)))throw new Error('请选择最终使用的表达名称。')
  for(const [owner,forms] of Object.entries(splits))for(const form of forms){
    if(targets.has(form)||detached.has(form)||Object.hasOwn(splits,form)||(Object.hasOwn(merged,form)&&merged[form]!==owner))
      throw new Error('该写法已有其他归属，请先撤销冲突的表达规则。')
    detached.add(form)
  }
  if([rules.joinedWords,rules.excludedWords,rules.excludedMemes,rules.addedMemes||[],Object.keys(rules.splitWords),Object.keys(rules.mergedWords)].some(rows=>rows.length>10000))throw new Error('每种规则最多 10000 条。')
  return rules
}
export function rulesKey(rules:Rules):string{
  return JSON.stringify({joinedWords:[...rules.joinedWords].sort(),excludedWords:[...rules.excludedWords].sort(),excludedMemes:[...rules.excludedMemes].sort(),
    splitWords:Object.entries(rules.splitWords).sort(([a],[b])=>a.localeCompare(b)),mergedWords:Object.entries(rules.mergedWords).sort(([a],[b])=>a.localeCompare(b)),
    mergedMemes:Object.entries(rules.mergedMemes||{}).sort(([a],[b])=>a.localeCompare(b)),
    splitMemes:Object.entries(rules.splitMemes||{}).sort(([a],[b])=>a.localeCompare(b)).map(([word,forms])=>[word,[...forms].sort()]),
    addedMemes:[...(rules.addedMemes||[])].sort()})
}
// Ranges use Python/Unicode code points, so emoji before a match must not shift highlighting.
export function highlighted(text:string,ranges:number[][]=[]):{text:string;match:boolean}[]{
  const chars=Array.from(text),active=chars.map((_,i)=>ranges.some(([a,b])=>i>=Number(a)&&i<Number(b)))
  const result:{text:string;match:boolean}[]=[]
  chars.forEach((char,i)=>{const last=result[result.length-1];if(last&&last.match===active[i])last.text+=char;else result.push({text:char,match:!!active[i]})})
  return result
}
