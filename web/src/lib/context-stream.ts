/** Actual source stages and corpus scan counts; no estimated overall percent. */
export type ContextProgress={stage:string;scanned?:number;total?:number;cached?:boolean}

export function contextProgressLabel(progress:ContextProgress):string{
 const names:Record<string,string>={source:'正在准备原文查询',waiting:'正在等待原始文件准备完成',verify:'正在校验原始文件指纹',parse:'正在读取并解析原始聊天文件',identity:'正在整理发送者信息',scope:'正在应用本报告的日期与成员范围',examples:'正在整理例句与隐私处理',segment:'正在准备基础分词'}
 if(progress.stage==='scan')return progress.cached?'已复用本词的检索结果':`已扫描 ${(progress.scanned||0).toLocaleString()} / ${(progress.total||0).toLocaleString()} 条消息`
 return names[progress.stage]||'正在查找原文'
}

/** Decode NDJSON across arbitrary UTF-8/chunk boundaries and require a result. */
export async function readContextStream<T>(response:Response,onProgress:(progress:ContextProgress)=>void,signal?:AbortSignal,
  onDiagnostic?:(value:unknown)=>void):Promise<T>{
 if(!response.body){
  onDiagnostic?.({localCode:'client.invalid_response',status:response.status,evidence:{subReason:'client_stream_eof'}})
  throw new Error('服务未返回原文查询数据，请重试')
 }
 const reader=response.body.getReader(),decoder=new TextDecoder()
 let pending=''
 function readLine(line:string):{result:T}|undefined{
  if(!line.trim())return
  signal?.throwIfAborted()
  let event:Record<string,unknown>
  try{event=JSON.parse(line)}catch{
   onDiagnostic?.({localCode:'client.invalid_response',status:response.status,evidence:{subReason:'client_invalid_json'}})
   throw new Error('原文查询响应格式无效，请重试')
  }
  if(event.type==='error'){
   onDiagnostic?.(event.diagnostic)
   throw new Error(typeof event.message==='string'&&event.message?event.message:'查找原文失败，请重试')
  }
  if(event.type==='progress')onProgress(event as ContextProgress)
  if(event.type==='result')return {result:event.result as T}
 }
 try{
  while(true){
   signal?.throwIfAborted()
   const {value,done}=await reader.read()
   signal?.throwIfAborted()
   pending+=decoder.decode(value,{stream:!done})
   let newline:number
   while((newline=pending.indexOf('\n'))>=0){
    const line=pending.slice(0,newline);pending=pending.slice(newline+1)
    const parsed=readLine(line);if(parsed)return parsed.result
   }
   if(done){const parsed=readLine(pending);if(parsed)return parsed.result;break}
  }
  onDiagnostic?.({localCode:'client.invalid_response',status:response.status,evidence:{subReason:'client_stream_eof'}})
  throw new Error('原文查询连接中断，请重试')
 }finally{await reader.cancel().catch(()=>{});reader.releaseLock()}
}
