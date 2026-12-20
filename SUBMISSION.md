# FogStop | A winter shuttle that tells you when to leave

A student waiting outside in Delhi fog has a different question from the campus transport office. The office knows the shuttle is 18 minutes late. The student needs to know whether there is still time to stay inside.

FogStop lets one dispatcher update every remaining stop. Each rider chooses a stop, walking time and arrival buffer in English or Hindi. The calculation allows for the bus to recover some time and shows the arithmetic. No home address or GPS permission is required.

In our simulated 07:35 scenario, the Model Town bus is expected at 07:58. Allowing four minutes of recovery, a six-minute walk and a three-minute buffer gives a 07:45 departure. When dispatch changes the delay to 30 minutes, the departure moves to 07:57. A cancellation removes the recommendation.

Powertools for AWS Lambda routes the Python API locally and logs dispatch updates. SQLite persists the demo. Version checks reject conflicting updates. The project includes an optional AWS SAM deployment template for HTTP API, Lambda and DynamoDB. The video shows the local build.

The recovery allowance is an illustrative assumption. A pilot would compare outdoor waiting time and missed pickups with the existing timetable.

OpenAI Codex assisted with design, code, tests, documentation and demo production. The video uses Microsoft Zira narration. Dependency credits are in the README.
