import hashlib
import json
from pathlib import Path

from azure.cosmos import CosmosClient


def main():
    settings = json.loads(Path('local.settings.json').read_text(encoding='utf-8'))
    values = settings.get('Values', {})

    endpoint = values['COSMOS_ENDPOINT']
    key = values['COSMOS_KEY']
    db_name = values.get('COSMOS_DATABASE', 'babycrydb')
    container_name = values.get('COSMOS_CONTAINER', 'inbox')

    shared_key = 'consume_test'
    item_id = hashlib.sha256(shared_key.encode('utf-8')).hexdigest()

    client = CosmosClient(endpoint, key)
    container = client.get_database_client(db_name).get_container_client(container_name)

    try:
        props = container.read()
        print('CONTAINER partitionKey:', props.get('partitionKey'))
        if 'partitionKeyDefinitionVersion' in props:
            print('CONTAINER partitionKeyDefinitionVersion:', props.get('partitionKeyDefinitionVersion'))
    except Exception as e:
        print('CONTAINER READ FAILED', type(e).__name__, str(e))

    try:
        item = container.read_item(item=item_id, partition_key=item_id)
        print('FOUND', item)
    except Exception as e:
        print('NOT FOUND', type(e).__name__, str(e))

    # Show a few ids to confirm what exists
    try:
        items = list(container.query_items(
            query='SELECT TOP 5 c.id, c.ts FROM c ORDER BY c.ts DESC',
            enable_cross_partition_query=True,
        ))
        print('TOP5', items)
    except Exception as e:
        print('QUERY FAILED', type(e).__name__, str(e))


if __name__ == '__main__':
    main()
