# Duavia partner REST API examples with Docker Compose

Fetch a partner’s OpenAPI contract, read paginated records and submit an update with preconditions. These Docker Compose examples also show how to track the result of a change and check access to a restricted object.

Run these commands from the repository root with Docker Compose v2 and PowerShell 7. The container calls an existing [Duavia](https://duavia.eu/en/) installation over HTTPS. Use a valid partner bearer credential and a network address allowed by that connection. Docker must trust the API certificate.

## Connect

Supply the API base URL ending in `/api` and the complete partner credential without the `Bearer` prefix. Compose mounts the token as a secret. The first run downloads the official Python image.

```powershell
$env:DUAVIA_API_URL = Read-Host 'HTTPS API base URL'
$env:DUAVIA_TOKEN = Read-Host 'Partner credential' -MaskInput
docker compose run --rm -T partner contract
```

The command requests `GET /api/openapi.json` twice. It expects HTTP 401 without a credential and HTTP 200 with the token. It checks the OpenAPI 3.1 document, server path, bearer scheme, operation identifiers, response codes and local references. An active connection can have no object grants.

## Read all pages

Choose an object key with a list operation in the partner portal. The command streams one JSON record per line and follows every opaque `next_cursor` until the API returns null. Write the records to a private location outside the checkout.

```powershell
$env:DUAVIA_OBJECT = Read-Host 'Readable object key'
$output = Read-Host 'New private JSON Lines file path'
docker compose run --rm -T partner read > $output
```

Use the file only after a zero exit code. An interrupted read can leave a partial file. Records reflect the partner's current filters and masks.

## Review a change

Choose an object with update permission and at least one precondition. Prepare a private UTF-8 JSON file containing one object with these three properties.

| Property | Value |
| --- | --- |
| `external_id` | String identifier from the previous read |
| `data` | Object containing the changed public fields and any required fields |
| `expected` | Object containing the original values required by the update contract |

Use the required fields in the update's `Expected` schema. Include the previous value for each changed field in `x-required-on-change`. Keep decimal values as strings and preserve JSON nulls. Never refresh the prior values automatically on a conflict.

```powershell
$change = Read-Host 'Private change file path'
Get-Content -Raw -Encoding utf8 -LiteralPath $change | docker compose run --rm -T partner review
```

The simulator processes the proposed update through `POST /api/portal/sandbox` without submitting it to the Inbox. A denial or conflict exits with an error. Ask the administrator about missing grants or the record owner about conflicting values. Approval in the simulator applies to the current state only.

## Submit and wait

**This command writes to the connected system.** Generate one key for the approved change and save it with the unchanged file before submission.

```powershell
$env:DUAVIA_IDEMPOTENCY_KEY = [guid]::NewGuid().ToString()
$env:DUAVIA_IDEMPOTENCY_KEY
```

```powershell
Get-Content -Raw -Encoding utf8 -LiteralPath $change | docker compose run --rm -T partner update
```

The command sends `PATCH` with `Idempotency-Key`, prints the accepted request ID and polls the status URL using `Retry-After`. It exits successfully only for `applied`. If submission was interrupted before the request ID arrived, retry the same file with the same key and partner connection. A different payload under that key returns HTTP 409.

Polling stops after about five minutes. Requests awaiting business approval can remain pending. Resume without resubmitting the update.

```powershell
$env:DUAVIA_REQUEST_ID = Read-Host 'Accepted request ID'
docker compose run --rm -T partner wait
```

For `rejected` or `conflict`, review the request in Duavia. Use a new key only for a new decision and command.

## Check an access boundary

Choose a real object that the partner must never list. Confirm its key with an administrator first. An unknown object also returns a denial.

```powershell
$env:DUAVIA_OBJECT = Read-Host 'Restricted object key'
docker compose run --rm -T partner boundary
Remove-Item Env:DUAVIA_TOKEN
```

The portal simulator evaluates list access without downloading records. An unexpected grant causes a nonzero exit. Escalate that result to the connection administrator.

## Run the public GitHub Actions workflow

In your repository, set the Actions secrets `DUAVIA_API_URL` and `DUAVIA_TOKEN` for a dedicated read-only partner. The runner needs network access to the API. Choose **Actions > Partner API contract > Run workflow** on `main`.

The workflow runs only on manual dispatch. It invokes the two contract GET requests above. It publishes only the pass or fail result and uploads no artifacts. Run `partner contract` locally to diagnose a failure.
