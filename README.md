# FogStop

**When should I leave home for a bus delayed by winter fog?**

FogStop turns one dispatch update into a personal leave time for each passenger. It runs in Chrome, in English and Hindi. The default simulation starts at the current IST minute and advances with the device clock. The route is fictional and has no live GPS feed. Choose **Replay 07:35** for the fixed scenario shown in the video.

## Run locally

With Python 3.11 or newer, run these commands in the project directory. On Windows, double-click **Start FogStop.cmd** to set up a local environment and open Chrome instead.

```sh
python -m pip install -r requirements.txt
python app.py
```

Open [My ride](http://127.0.0.1:8734/) and [Dispatch](http://127.0.0.1:8734/#dispatch) in separate tabs. The first installation needs internet access. The app itself runs offline on this computer. Keep the terminal open. Press Ctrl+C to stop the server.

## Try the demo

1. Choose **Replay 07:35** in both views, or use [the recorded rider scenario](http://127.0.0.1:8734/?mode=replay&walk=6&early=3&stop=3) and [replay dispatch](http://127.0.0.1:8734/?mode=replay#dispatch). At Model Town, a scheduled 07:40 pickup is delayed by 18 minutes. The rider has a six-minute walk and wants to arrive three minutes early.
2. Open **How it works**. The estimate is 07:58. Allow four minutes for possible recovery across two legs, then subtract the walk and buffer. Leave at **07:45**, ten minutes from the scenario clock.
3. Increase the walk to ten minutes. The leave time moves to 07:41. Return it to six minutes.
4. In **Dispatch**, select **+30** and **Publish to riders**. The Model Town estimate becomes 08:10. The leave time moves to 07:57. Previously completed stops stay fixed. Visible tabs poll every three seconds and returning tabs refresh immediately.
5. Choose Hindi or another stop. The leave time responds to the rider's own preferences.
6. Select **AWS Lambda Powertools** in the footer. Inspect the runtime version, request identifier and JSON response.
7. In Dispatch, set service status to **Cancelled** and publish. Timing advice disappears. **Reset demo** restores the initial delay and clears the sample change history. The version counter keeps increasing to prevent stale writes.

## How AWS fits

Chrome sends GET /trip and POST /dispatch to the Python handler. [Powertools for AWS Lambda (Python)](https://github.com/aws-powertools/powertools-lambda-python) resolves the HTTP API v2 events, parses requests, serializes responses and logs dispatch changes. The local server adapts HTTP requests into that event shape. The application reads the request ID from the event. In local mode the adapter generates that ID.

The local build uses SQLite with a conditional update on the previous trip version. Two operators editing the same version cannot silently overwrite each other. The loser gets HTTP 409. The last eight updates are retained in the simulation. The screen suppresses time advice after a failed refresh. A working server with old operator information would need a separate freshness policy in a live system.

The optional AWS SAM template connects HTTP API, Lambda and DynamoDB. This cloud path has not been deployed or integration-tested. DynamoDB uses a conditional PutItem on the same version. The Lambda runtime supplies boto3. A deployment creates a public simulation that anyone can edit and may incur charges. Use only fictional data. Run SAM from a clean copy without a local database, virtual environment or other private files. Production would need authenticated dispatch, access controls, rate limits and service monitoring.

### CloudFormation option

Run `python build_stack.py` to regenerate `FogStop-stack.json` from the current UI and handler. Upload that JSON as a template in CloudFormation to create a new stack. It embeds the source and uses the regional AWS Powertools layer from the public SSM parameter. The stack creates a Lambda execution role with access to the demo table and basic logging, an HTTP API and a DynamoDB table. Review IAM changes, public access and possible charges before deployment. The output named Url is the app address. The included template.yaml is the alternative SAM CLI build. Use a single deployment method.

## Verify

```sh
python -m unittest -v test_app
python browser_tests.py
```

The 13 backend tests cover input validation, conflicting writes, cancellation, stale writes after reset, departures, status boundaries and 73,440 combinations of delay, remaining stop, walk and buffer. The DynamoDB adapter test uses a stub. The enumeration tests arithmetic and state consistency. It does not establish real-world prediction accuracy.

The 35 browser checks use two independent views in headless Chrome, a disposable browser profile and a temporary local database. Set the CHROME environment variable to your Chrome executable if it is installed outside the default location. Checks include the current IST clock, elapsed waits, replay, automatic updates, fast taps, switching languages mid-edit, stale drafts, network failures, timeouts, recovery, cancellation while reading a calculation, and invalid HTTP requests.

## Scope and assumptions

- The trip starts in progress. Two departures are already recorded. The simulation supports total delays of 10 to 60 minutes or cancellation.
- The recovery allowance is two minutes per remaining leg, capped by the delay and time until arrival. This is a scenario assumption. An actual bus could arrive earlier.
- The departure calculation uses the earlier estimate. Extra indoor minutes count only time still available compared with leaving on the original schedule. Use the Share link to carry the current run's start minute to another browser. New visits after 90 minutes start a new simulated run. The rider clock uses 24-hour IST.
- Stop links omit the rider's walk and buffer. On loopback, links work on this device only. Rider preferences are saved in browser storage. No account, street address or GPS permission is requested.
- Both roles are available to everyone for judging. The demo header on writes is a request marker and provides no authentication.

## Credits and disclosure

Built with OpenAI Codex for implementation, testing, original inline SVG artwork, documentation and demo scripting. The video uses Chrome screen captures, Microsoft Zira synthetic narration and FFmpeg for encoding. The route, times and outcomes are illustrative. No field trial has been conducted.

The Python dependency [Powertools for AWS Lambda](https://github.com/aws-powertools/powertools-lambda-python/blob/develop/LICENSE) is open source under the MIT license. Its dependencies include [JMESPath](https://github.com/jmespath/jmespath.py) and [typing_extensions](https://github.com/python/typing_extensions). Dependencies are installed separately. No third-party image assets or fonts are bundled.

See the [Winter Hacks brief](https://www.wemakedevs.org/aws/winter) and [submission rules](https://www.wemakedevs.org/aws/winter/rules).
