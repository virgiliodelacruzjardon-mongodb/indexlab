// Run with: mongosh --quiet --file seed_btree_lab.js
const dbName = "btree_demo";
const collName = "records";
const target = db.getSiblingDB(dbName);
const coll = target.getCollection(collName);

coll.drop();

const batchSize = 1000;
const total = 50000;
for (let start = 0; start < total; start += batchSize) {
  const docs = [];
  const end = Math.min(start + batchSize, total);
  for (let i = start; i < end; i++) {
    docs.push({
      value: i,
      category: i % 10,
      payload: "x".repeat(128)
    });
  }
  coll.insertMany(docs, { ordered: false });
}

const indexName = coll.createIndex(
  { value: 1 },
  { name: "demo_value_1" }
);

printjson({
  database: dbName,
  collection: collName,
  documents: coll.countDocuments(),
  index: indexName,
  indexes: coll.getIndexes()
});
