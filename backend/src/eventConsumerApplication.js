import {createElasticsearchEventIndexStore} from "./elasticsearchEventIndexStore.js";
import {createEventConsumerService} from "./eventConsumerService.js";

/** Injected clients; does not create resources or start work until start().
 * Verify a single pre-existing concrete index before consuming. A successful
 * read is not proof of privileges, future identity, retention or a race-free
 * index lifecycle. The operator must prevent index deletion, auto-creation,
 * aliases and rollover for the entire deduplication window.
 */
export function createEventConsumerApplication({client,index,connect,workerOptions}) {
  if (!client || typeof client.indices?.get !== "function" || typeof client.close !== "function") throw new Error("invalid consumer Elasticsearch client");
  const store=createElasticsearchEventIndexStore({client,index});
  const service=createEventConsumerService({connect,store,...(workerOptions ? {workerOptions} : {})});
  let started=false, stopped=false, checking=false, failure=null, closePromise=null;
  function closeClient() {
    if (!closePromise) closePromise=Promise.resolve().then(()=>client.close()).catch(()=>{});
    return closePromise;
  }
  async function start() {
    if (started || stopped) throw new Error("consumer application cannot restart");
    started=true; checking=true;
    try {
      const result=await client.indices.get({index});
      if (!result || typeof result !== "object" || Array.isArray(result) ||
          Object.keys(result).length !== 1 || !Object.hasOwn(result,index)) throw new Error("index must be concrete");
      if (!stopped) await service.start();
    } catch {
      failure="index_preflight"; stopped=true; service.stop(); void closeClient();
    } finally {checking=false;}
  }
  function stop() {stopped=true;service.stop();void closeClient();return status();}
  function status() {return {started,stopped,checking,failure,consumer:service.status()};}
  return {start,stop,status};
}
