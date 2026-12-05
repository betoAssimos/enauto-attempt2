ENAUTO Lab 17 — Model-driven telemetry on IOS XE
Results:
 - CLI subscription: 17
 - NETCONF subscription: 18
 - RESTCONF subscription 19

## Overview
router: 172.20.20.19 VRF clab-mgmt
Collector: 172.20.20.1:57000
Collector config: telegraf.config

## CLI
1. Baselline and management path
show interfaces GigabitEthernet1
show platform software yang-management process
show vrf
ping vrf clab-mgmt 172.20.20.1 source GigabitEthernet1

## Check cacpabilities:
1. open NETCONF on Ubuntu
ssh -F /dev/null -p 830 -s admin@172.20.20.19 netconf
2. Send hello
<hello xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">
  <capabilities>
    <capability>urn:ietf:params:netconf:base:1.0</capability>
  </capabilities>
</hello>]]>]]>

### RPC 1 — Read operational data with a subtree filter. Send in NETCONF:
<rpc message-id="1" xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">
  <get>
    <filter type="subtree">
      <interfaces-state xmlns="urn:ietf:params:xml:ns:yang:ietf-interfaces">
        <interface>
          <name>GigabitEthernet1</name>
          <statistics><in-octets/></statistics>
        </interface>
      </interfaces-state>
    </filter>
  </get>
</rpc>]]>]]>

## Configure subscription 17 on IOS XE CLI:
configure terminal
telemetry ietf subscription 17
 stream yang-push
 filter xpath /if:interfaces-state/interface[name="GigabitEthernet1"]/statistics/in-octets
 update-policy periodic 1000
 encoding encode-kvgpb
 source-vrf clab-mgmt
 receiver ip address 172.20.20.1 57000 protocol grpc-tcp
end

show telemetry ietf subscription 17 detail
ping vrf clab-mgmt 172.20.20.1 source GigabitEthernet1

## Run collector:
docker run --rm --name mdt17-collector \
  -p 172.20.20.1:57000:57000/tcp \
  --mount "type=bind,src=$HOME/enauto-attempt2/labs/13-MDT/telegraf.conf,dst=/etc/telegraf/telegraf.conf,readonly" \
  telegraf:1.34

### To follow output in a different terminal:
docker logs --since 0s --follow mdt17-collector

## Read the CLI configuration back through NETCONF
### RPC 2 — Read subscription 17 from the running datastore:

<rpc message-id="2" xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">
  <get-config>
    <source><running/></source>
    <filter type="subtree">
      <mdt-config-data xmlns="http://cisco.com/ns/yang/Cisco-IOS-XE-mdt-cfg">
        <mdt-subscription>
          <subscription-id>17</subscription-id>
          <base/>
          <mdt-receivers/>
        </mdt-subscription>
      </mdt-config-data>
    </filter>
  </get-config>
</rpc>]]>]]>

## Configure subscription 18 through NETCONF
### RPC 3 - 
<rpc-reply xmlns="urn:ietf:params:xml:ns:netconf:base:1.0" message-id="3" xmlns:nc="urn:ietf:params:xml:ns:netconf:base:1.0"><ok/></rpc-reply>]]>]]><rpc message-id="4" xmlns="urn:ietf:params:xml:ns:netconf:base:1.0"
     xmlns:nc="urn:ietf:params:xml:ns:netconf:base:1.0">
  <edit-config>
    <target><running/></target>
    <config>
      <mdt-config-data xmlns="http://cisco.com/ns/yang/Cisco-IOS-XE-mdt-cfg">
        <mdt-subscription nc:operation="replace">
          <subscription-id>18</subscription-id>
          <base>
            <stream>yang-push</stream>
            <encoding>encode-kvgpb</encoding>
            <source-vrf>clab-mgmt</source-vrf>
            <period>1000</period>
                        <xpath>/if:interfaces-state/interface[name="GigabitEthernet1"]/statistics/in-octets</xpath>
          </base>
          <mdt-receivers>
            <address>172.20.20.1</address>
            <port>57000</port>
            <protocol>grpc-tcp</protocol>
          </mdt-receivers>
        </mdt-subscription>
      </mdt-config-data>
    </config>
  </edit-config>
</rpc>]]>]]>

## Configure subscription 19 through RESTCONF
## Check subscription 18 JSON
curl --insecure --user admin \
  --header 'Accept: application/yang-data+json' \
  --write-out '\nHTTP %{http_code}\n' \
  'https://172.20.20.19/restconf/data/Cisco-IOS-XE-mdt-cfg:mdt-config-data/mdt-subscription=18'

## Create JSON body for subscription 19
{
  "Cisco-IOS-XE-mdt-cfg:mdt-subscription": [
    {
      "subscription-id": 19,
      "base": {
        "stream": "yang-push",
        "encoding": "encode-kvgpb",
        "source-vrf": "clab-mgmt",
        "period": 1000,
        "xpath": "/if:interfaces-state/interface[name=\"GigabitEthernet1\"]/statistics/in-octets"
      },
      "mdt-receivers": [
        {
          "address": "172.20.20.1",
          "port": 57000,
          "protocol": "grpc-tcp"
        }
      ]
    }
  ]
}

## Create the entry:
curl --insecure --user admin \
  --request POST \
  --header 'Content-Type: application/yang-data+json' \
  --header 'Accept: application/yang-data+json' \
  --data-binary "@$HOME/enauto-attempt2/labs/13-MDT/subscription-19.json" \
  --write-out '\nHTTP %{http_code}\n' \
  'https://172.20.20.19/restconf/data/Cisco-IOS-XE-mdt-cfg:mdt-config-data'

## Inspect
docker logs --tail 30 mdt17-collector

## Compare the configurations and the delivered values
At xe#:
show telemetry ietf subscription all
show running-config | section ^telemetry ietf subscription

## Fault injection
Router config:
configure terminal
telemetry ietf subscription 19
 no receiver ip address 172.20.20.1 57000 protocol grpc-tcp
end