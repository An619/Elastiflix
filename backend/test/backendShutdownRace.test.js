import {test,mock} from 'node:test';
import assert from 'node:assert/strict';
import {EventEmitter} from 'node:events';

process.env.SEARCH_EVENT_MODE='legacy';
process.env.RABBITMQ_URL='amqp://synthetic';
delete process.env.REDIS_URL;
delete process.env.REDIS_HOST;
let resolveConnection;
const pending=new Promise(resolve=>{resolveConnection=resolve;});
let closes=0, channelCreates=0;
const connection=new EventEmitter();
connection.close=async()=>{closes++;};
connection.createChannel=async()=>{channelCreates++; throw Error('must not run');};
mock.module('amqplib',{defaultExport:{connect:()=>pending}});
const connector={async onSearch(){return {results:[]};},async onAutocomplete(){return {results:[]};}};
for(const name of ['SearchConnector','RerankConnector','SemanticConnector','HybridConnector'])
  mock.module(`../src/${name}.js`,{defaultExport:connector});

test('late broker connection is closed rather than attached after shutdown',async()=>{
  const exits=[];
  const exit=mock.method(process,'exit',code=>{exits.push(code);});
  try {
    await import('../src/Backend.js');
    process.emit('SIGTERM');
    await new Promise(resolve=>setImmediate(resolve));
    assert.deepEqual(exits,[0]);
    resolveConnection(connection);
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(closes,1);
    assert.equal(channelCreates,0);
  } finally {exit.mock.restore();}
});
