const d = db.getSiblingDB('db_avsa');
// Spring guarda los decimales como texto; el seed usa Decimal128 y el analitico los leia como 0.
for (const [c, f] of [['products', 'unitPrice'], ['agrochemicals', 'maxDose']])
  d[c].updateMany({[f]: {$type: 'decimal'}}, [{$set: {[f]: {$toString: '$' + f}}}]);
// Marcador: la siembra termino. db-init lo espera.
d.deploy_marker.replaceOne({_id: 'seed-ok'}, {_id: 'seed-ok', at: new Date()}, {upsert: true});
