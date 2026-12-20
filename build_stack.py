"""Build the self-contained SAM template for the AWS CloudFormation console."""
import base64
import gzip
import json
from pathlib import Path

root=Path(__file__).resolve().parent

def template():
    html = base64.b64encode(gzip.compress((root/'index.html').read_bytes(),mtime=0)).decode('ascii')
    # Keep the API and the UI identical to the locally tested source.
    code = (root/'app.py').read_text(encoding='utf-8').split('class Local(')[0]
    code = code.replace('(ROOT/"index.html").read_text(encoding="utf-8")','PAGE')
    code += '\nimport base64, gzip\nPAGE = gzip.decompress(base64.b64decode('+repr(html)+')).decode("utf-8")\n'
    compile(code,'index.py','exec')
    properties={
        "InlineCode":code,"Handler":"index.handler","Runtime":"python3.13",
        "Timeout":8,"MemorySize":256,
        "Layers":["{{resolve:ssm:/aws/service/powertools/python/x86_64/python3.13/latest}}"],
        "Environment":{"Variables":{"TRIP_TABLE":{"Ref":"Trips"}}},
        "Policies":[{"Statement":[{"Effect":"Allow","Action":["dynamodb:GetItem","dynamodb:PutItem"],
                                   "Resource":{"Fn::GetAtt":["Trips","Arn"]}}]}],
        "Events":{key:{"Type":"HttpApi","Properties":{"ApiId":{"Ref":"Gateway"},"Method":method,"Path":path}}
            for key,method,path in [('Home','GET','/'),('ReadTrip','GET','/trip'),('ChangeTrip','POST','/dispatch')]}
    }
    return {
        "AWSTemplateFormatVersion":"2010-09-09",
        "Transform":"AWS::Serverless-2016-10-31",
        "Description":"FogStop public hackathon simulation. Any visitor can update the shared fictional trip.",
        "Resources":{
          "Trips":{"Type":"AWS::DynamoDB::Table","Properties":{"BillingMode":"PAY_PER_REQUEST",
            "AttributeDefinitions":[{"AttributeName":"id","AttributeType":"S"}],
            "KeySchema":[{"AttributeName":"id","KeyType":"HASH"}]}},
          "Gateway":{"Type":"AWS::Serverless::HttpApi","Properties":{"StageName":"$default",
            "DefaultRouteSettings":{"ThrottlingRateLimit":8,"ThrottlingBurstLimit":16}}},
          "Shuttle":{"Type":"AWS::Serverless::Function","Properties":properties}},
        "Outputs":{"Url":{"Value":{"Fn::Sub":"https://"+'$'+"{Gateway}.execute-api."+'$'+"{AWS::Region}."+'$'+"{AWS::URLSuffix}/"}}}
    }
if __name__=='__main__':
    data=json.dumps(template(),separators=(',',':'),ensure_ascii=True)
    assert len(data.encode())<=51200
    (root/'FogStop-stack.json').write_text(data,encoding='ascii')
    print("Template bytes",len(data))

