from copy import deepcopy
from datetime import datetime, timedelta, timezone
from uuid import UUID


class FakeResponse:
    def __init__(self, data=None, count=None):
        self.data = data or []
        self.count = count


class FakeAuth:
    def __init__(self):
        self.sign_up_response = None
        self.sign_in_response = None
        self.get_user_response = None

    def sign_up(self, payload):
        return self.sign_up_response

    def sign_in_with_password(self, payload):
        return self.sign_in_response

    def get_user(self, jwt):
        return self.get_user_response


class FakePostgrest:
    def __init__(self):
        self.access_token = None

    def auth(self, access_token):
        self.access_token = access_token


class FakeBucket:
    def __init__(self):
        self.objects = {}
        self.error = None

    def _fail_if_asked(self):
        if self.error:
            raise self.error

    def upload(self, path, content, options):
        self._fail_if_asked()
        self.objects[path] = (content.read_bytes(), options["content-type"])

    def download(self, path):
        self._fail_if_asked()
        return self.objects[path][0]

    def create_signed_url(self, path, expires_in, options):
        self._fail_if_asked()
        download = options.get("download", "")
        return {"signedURL": f"https://storage.test/{path}?download={download}"}

    def remove(self, paths):
        self._fail_if_asked()
        for path in paths:
            self.objects.pop(path, None)


class FakeStorage:
    def __init__(self):
        self.files = FakeBucket()

    def from_(self, bucket):
        assert bucket == "files"
        return self.files


class FakeRpc:
    def __init__(self, data):
        self.data = data

    def execute(self):
        return FakeResponse(data=self.data)


class FakeSupabaseClient:
    def __init__(self, tables=None):
        self.tables = {
            table_name: deepcopy(rows)
            for table_name, rows in (tables or {}).items()
        }
        self.operations = []
        self.auth = FakeAuth()
        self.postgrest = FakePostgrest()
        self.storage = FakeStorage()
        self.storage_total = 1000
        self.backup_token = "backup-token"
        self.search_results = []
        self.searches = []
        self._next_id = 1
        self.execute_errors = []

    def table(self, table_name):
        return FakeQuery(self, table_name)

    def rpc(self, name, params=None):
        if name == "storage_usage":
            contents = self.storage.files.objects.values()
            used = sum(len(content) for content, _ in contents)
            return FakeRpc([{"used": used, "total": self.storage_total}])
        if name == "search_saved":
            self.searches.append(params)
            return FakeRpc(deepcopy(self.search_results))
        assert name == "is_backup_token"
        return FakeRpc(params["candidate"] == self.backup_token)

    def seed(self, table_name, rows):
        self.tables[table_name] = deepcopy(rows)

    def _generate_id(self):
        value = str(UUID(int=self._next_id))
        self._next_id += 1
        return value


class FakeQuery:
    def __init__(self, client, table_name):
        self.client = client
        self.table_name = table_name
        self.operation = None
        self.payload = None
        self.columns = "*"
        self.filters = []
        self.order_field = None
        self.order_desc = False
        self.limit_value = None
        self._negate_next_filter = False

    def select(self, columns="*"):
        if self.operation is None:
            self.operation = "select"
            self.columns = columns
        return self

    def insert(self, payload):
        self.operation = "insert"
        self.payload = deepcopy(payload)
        return self

    def upsert(self, payload):
        self.operation = "upsert"
        self.payload = deepcopy(payload)
        return self

    def update(self, payload):
        self.operation = "update"
        self.payload = deepcopy(payload)
        return self

    def delete(self):
        self.operation = "delete"
        return self

    def eq(self, field, value):
        self.filters.append(("eq", field, value))
        return self

    def neq(self, field, value):
        self.filters.append(("neq", field, value))
        return self

    def lte(self, field, value):
        self.filters.append(("lte", field, value))
        return self

    def gt(self, field, value):
        self.filters.append(("gt", field, value))
        return self

    def is_(self, field, value):
        operator = "not_is" if self._negate_next_filter else "is"
        self.filters.append((operator, field, value))
        self._negate_next_filter = False
        return self

    @property
    def not_(self):
        self._negate_next_filter = True
        return self

    def order(self, field, desc=False):
        self.order_field = field
        self.order_desc = desc
        return self

    def limit(self, value):
        self.limit_value = value
        return self

    def execute(self):
        if self.client.execute_errors:
            error = self.client.execute_errors.pop(0)
            if error is not None:
                raise error

        rows = self.client.tables.setdefault(self.table_name, [])

        if self.operation == "insert":
            inserted_rows = self.payload
            if not isinstance(inserted_rows, list):
                inserted_rows = [inserted_rows]

            result = []
            for payload in inserted_rows:
                row = deepcopy(payload)
                row.setdefault("id", self.client._generate_id())
                now = datetime.now(timezone.utc).isoformat()
                row.setdefault("created_at", now)
                row.setdefault("updated_at", now)
                rows.append(row)
                result.append(deepcopy(row))
                if self.table_name == "files":
                    self._add_file_text(row)
        elif self.operation == "upsert":
            # Las tablas que usan upsert tienen user_id como clave primaria.
            rows[:] = [
                row for row in rows
                if row["user_id"] != self.payload["user_id"]
            ]
            rows.append(deepcopy(self.payload))
            result = [deepcopy(self.payload)]
        elif self.operation == "update":
            result = []
            for row in rows:
                if self._matches(row):
                    row.update(deepcopy(self.payload))
                    result.append(deepcopy(row))
        elif self.operation == "delete":
            result = []
            remaining = []
            for row in rows:
                if self._matches(row):
                    result.append(deepcopy(row))
                else:
                    remaining.append(row)
            self.client.tables[self.table_name] = remaining
        else:
            result = [deepcopy(row) for row in rows if self._matches(row)]
            if "file_texts(" in self.columns:
                texts = {
                    text["file_id"]: text
                    for text in self.client.tables.get("file_texts", [])
                }
                for row in result:
                    row["file_texts"] = deepcopy(texts.get(row["id"]))

        if self.order_field is not None:
            result.sort(
                key=lambda row: row.get(self.order_field),
                reverse=self.order_desc
            )

        if self.limit_value is not None:
            result = result[:self.limit_value]

        operation = {
            "table": self.table_name,
            "operation": self.operation,
            "payload": deepcopy(self.payload),
            "filters": deepcopy(self.filters),
            "result": deepcopy(result),
        }
        self.client.operations.append(operation)

        return FakeResponse(data=result, count=len(result))

    def _add_file_text(self, file):
        """Lo que hace el trigger files_add_text."""
        read_after = datetime.now(timezone.utc) + timedelta(minutes=1)
        self.client.tables.setdefault("file_texts", []).append({
            "file_id": file["id"],
            "user_id": file["user_id"],
            "status": "pending",
            "summary": "",
            "content": "",
            "attempts": 0,
            "read_after": read_after.isoformat(),
        })

    def _matches(self, row):
        for operator, field, value in self.filters:
            row_value = row.get(field)
            if operator == "eq" and row_value != value:
                return False
            if operator == "neq" and row_value == value:
                return False
            if operator == "lte" and self._compare(row_value, value) > 0:
                return False
            if operator == "lte" and row_value is None:
                return False
            if operator == "gt" and row_value is None:
                return False
            if operator == "gt" and self._compare(row_value, value) <= 0:
                return False
            if operator == "is" and value == "null" and row_value is not None:
                return False
            if (
                operator == "not_is"
                and value == "null"
                and row_value is None
            ):
                return False
        return True

    @staticmethod
    def _compare(left, right):
        if left is None:
            return -1

        if isinstance(left, str) and isinstance(right, str):
            try:
                left = datetime.fromisoformat(left)
                right = datetime.fromisoformat(right)
            except ValueError:
                pass

        if left < right:
            return -1
        if left > right:
            return 1
        return 0
