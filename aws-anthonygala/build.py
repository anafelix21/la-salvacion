"""Genera cloudformation.yaml a partir de src/ y k8s/.  Uso: python build.py"""
import base64, io, lzma, pathlib, tarfile

ROOT = pathlib.Path(__file__).parent
SEED = ROOT.parent / "ASE251S4_T08-be" / "seed-mongodb-s4.js"
USERDATA_LIMIT = 16384
TEMPLATE_LIMIT = 51200


def pack(files):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, path in files:
            data = path.read_bytes().replace(b"\r\n", b"\n")
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o755 if name.endswith(".sh") else 0o644
            tar.addfile(info, io.BytesIO(data))
    return base64.b64encode(lzma.compress(buffer.getvalue(), preset=9 | lzma.PRESET_EXTREME)).decode()


def userdata(payload, env, script):
    lines = ["#!/bin/bash", "mkdir -p /opt/avsa && cd /opt/avsa",
             f"echo '{payload}' | base64 -d | tar xJ", *[f"export {e}" for e in env], f"bash /opt/avsa/{script}"]
    size = sum(len(l) + 1 for l in lines)
    print(f"UserData {script}: {size}/{USERDATA_LIMIT} bytes")
    assert size < USERDATA_LIMIT - 400
    return "\n".join(" " * 10 + l for l in lines)


master = pack([(f"k8s/{p.name}", p) for p in sorted((ROOT / "k8s").glob("*.yaml"))]
              + [(p.name, p) for p in [ROOT / "src/master.sh", *sorted((ROOT / "src").glob("avsa-*.sh"))]])
mongo = pack([("seed.js", SEED), ("mongo-fix.js", ROOT / "src/mongo-fix.js"), ("mongo.sh", ROOT / "src/mongo.sh")])

WORKERS = [("Frontend", "frontend", "t3.small", 11, 20), ("Backend1", "backend1", "t3.medium", 12, 20),
           ("Backend2", "backend2", "t3.small", 13, 20), ("Observability", "observability", "t3.large", 14, 30)]


def instance(logical, name, kind, ip, disk, sg, ud):
    return f"""  {logical}:
    Type: AWS::EC2::Instance
    DependsOn: [DefaultRoute, SubnetRouteA]
    Properties:
      ImageId: !Ref UbuntuAmi
      InstanceType: {kind}
      KeyName: !Ref KeyName
      IamInstanceProfile: !If [HasProfile, !Ref InstanceProfile, !Ref AWS::NoValue]
      SubnetId: !Ref SubnetA
      PrivateIpAddress: 10.40.1.{ip}
      SecurityGroupIds: [!GetAtt {sg}.GroupId]
      BlockDeviceMappings: [{{DeviceName: /dev/sda1, Ebs: {{VolumeSize: {disk}, VolumeType: gp3, Encrypted: true}}}}]
      Tags: [{{Key: Name, Value: {name}}}]
      UserData:
        Fn::Base64: !Sub |
{ud}
"""


def worker(logical, role, kind, ip, disk):
    ud = f"""#!/bin/bash
exec > >(tee -a /var/log/avsa-worker.log) 2>&1
until curl -sfk -o /dev/null -w '%{{http_code}}' https://10.40.1.10:6443/ping; do sleep 3; done
until curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION='${{K3sVersion}}' K3S_URL=https://10.40.1.10:6443 K3S_TOKEN='${{ClusterToken}}' sh -s - agent --node-name k8s-node-{role} --node-label role={role} --node-taint role={role}:NoSchedule; do sleep 5; done"""
    return instance(f"Node{logical}", f"k8s-node-{role}", kind, ip, disk, "ClusterSG",
                    "\n".join(" " * 10 + l for l in ud.splitlines()))


SUBNETS = "".join(f"""  Subnet{x}:
    Type: AWS::EC2::Subnet
    Properties:
      VpcId: !Ref Vpc
      CidrBlock: 10.40.{n}.0/24
      AvailabilityZone: !Select [{n - 1}, !GetAZs '']
      MapPublicIpOnLaunch: true
      Tags: [{{Key: Name, Value: anthonygala-subnet-{x.lower()}}}]
  SubnetRoute{x}:
    Type: AWS::EC2::SubnetRouteTableAssociation
    Properties: {{SubnetId: !Ref Subnet{x}, RouteTableId: !Ref RouteTable}}
""" for n, x in [(1, "A"), (2, "B")])

PORTS = [(22, "SSH"), (30000, "Frontend"), (30001, "Backend 1 Swagger"), (30002, "Backend 2 Swagger"),
         (30090, "Prometheus"), (30300, "Grafana")]
INGRESS = "\n".join(f"        - {{IpProtocol: tcp, FromPort: {p}, ToPort: {p}, CidrIp: !Ref AllowedCidr, Description: {d}}}" for p, d in PORTS)

template = f"""AWSTemplateFormatVersion: '2010-09-09'
Description: AVSA T08 Anthony Gala - VPC, EC2 (K3s multinodo + MongoDB), RDS SQL Server y EBS. Kafka, Prometheus y Grafana en el nodo 4.
# Archivo generado por build.py: edita src/ y k8s/, no este archivo.
Parameters:
  DockerUser: {{Type: String, Default: anthonygala}}
  ImageTag: {{Type: String, Default: '2.0'}}
  KeyName: {{Type: 'AWS::EC2::KeyPair::KeyName', Default: vockey, Description: vockey en AWS Academy Learner Lab}}
  InstanceProfile: {{Type: String, Default: LabInstanceProfile, Description: Debe permitir rds DescribeDBInstances. Vacio = usar avsa-rds a mano}}
  AllowedCidr: {{Type: String, Default: 0.0.0.0/0, Description: IPs que pueden entrar a los puertos publicos}}
  DbCidr: {{Type: String, Default: 0.0.0.0/0, AllowedPattern: '[0-9.]+/[0-9]{{1,2}}', Description: IPs que pueden usar Compass y SSMS. Por defecto cualquier red}}
  SqlPassword: {{Type: String, NoEcho: true, Default: AnthonyGala2026x, AllowedPattern: '[A-Za-z0-9]{{8,40}}', Description: Tambien es la clave admin de Grafana}}
  MongoPassword: {{Type: String, NoEcho: true, Default: AnthonyMongo2026x, AllowedPattern: '[A-Za-z0-9]{{8,40}}'}}
  ClusterToken: {{Type: String, NoEcho: true, Default: anthonygala-final-2026, AllowedPattern: '[A-Za-z0-9-]{{16,60}}'}}
  K3sVersion: {{Type: String, Default: v1.34.13+k3s1}}
  RdsClass: {{Type: String, Default: db.t3.small, AllowedValues: [db.t3.micro, db.t3.small, db.t3.medium]}}
  UbuntuAmi:
    Type: AWS::SSM::Parameter::Value<AWS::EC2::Image::Id>
    Default: /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id
Conditions:
  HasProfile: !Not [!Equals [!Ref InstanceProfile, '']]
Resources:
  # ---------- Amazon VPC ----------
  Vpc:
    Type: AWS::EC2::VPC
    Properties:
      CidrBlock: 10.40.0.0/16
      EnableDnsSupport: true
      EnableDnsHostnames: true
      Tags: [{{Key: Name, Value: anthonygala-vpc}}]
  Igw:
    Type: AWS::EC2::InternetGateway
  IgwAttach:
    Type: AWS::EC2::VPCGatewayAttachment
    Properties: {{VpcId: !Ref Vpc, InternetGatewayId: !Ref Igw}}
  RouteTable:
    Type: AWS::EC2::RouteTable
    Properties: {{VpcId: !Ref Vpc}}
  DefaultRoute:
    Type: AWS::EC2::Route
    DependsOn: IgwAttach
    Properties: {{RouteTableId: !Ref RouteTable, DestinationCidrBlock: 0.0.0.0/0, GatewayId: !Ref Igw}}
{SUBNETS}  # ---------- Security Groups ----------
  ClusterSG:
    Type: AWS::EC2::SecurityGroup
    Properties:
      GroupName: !Sub '${{AWS::StackName}}-cluster-sg'
      GroupDescription: Cluster Kubernetes
      VpcId: !Ref Vpc
      SecurityGroupIngress:
{INGRESS}
        - {{IpProtocol: tcp, FromPort: 1433, ToPort: 1433, CidrIp: !Ref DbCidr, Description: SSMS por el master}}
        - {{IpProtocol: tcp, FromPort: 27017, ToPort: 27017, CidrIp: !Ref DbCidr, Description: Compass por el master}}
      Tags: [{{Key: Name, Value: anthonygala-cluster-sg}}]
  ClusterInternal:
    Type: AWS::EC2::SecurityGroupIngress
    Properties:
      GroupId: !GetAtt ClusterSG.GroupId
      IpProtocol: '-1'
      SourceSecurityGroupId: !GetAtt ClusterSG.GroupId
      Description: Trafico interno entre nodos
  MongoSG:
    Type: AWS::EC2::SecurityGroup
    Properties:
      GroupName: !Sub '${{AWS::StackName}}-mongodb-sg'
      GroupDescription: MongoDB 27017 solo desde el cluster
      VpcId: !Ref Vpc
      SecurityGroupIngress:
        - {{IpProtocol: tcp, FromPort: 22, ToPort: 22, CidrIp: !Ref AllowedCidr, Description: SSH}}
        - {{IpProtocol: tcp, FromPort: 27017, ToPort: 27017, SourceSecurityGroupId: !GetAtt ClusterSG.GroupId, Description: MongoDB desde el cluster}}
      Tags: [{{Key: Name, Value: anthonygala-mongodb-sg}}]
  RdsSG:
    Type: AWS::EC2::SecurityGroup
    Properties:
      GroupName: !Sub '${{AWS::StackName}}-rds-sg'
      GroupDescription: SQL Server 1433 solo desde el cluster
      VpcId: !Ref Vpc
      SecurityGroupIngress:
        - {{IpProtocol: tcp, FromPort: 1433, ToPort: 1433, SourceSecurityGroupId: !GetAtt ClusterSG.GroupId, Description: SQL Server desde el cluster}}
      Tags: [{{Key: Name, Value: anthonygala-rds-sg}}]
  # ---------- Amazon RDS (se crea en paralelo al cluster) ----------
  RdsSubnets:
    Type: AWS::RDS::DBSubnetGroup
    Properties:
      DBSubnetGroupDescription: Subredes RDS AVSA Anthony Gala
      SubnetIds: [!Ref SubnetA, !Ref SubnetB]
  Rds:
    Type: AWS::RDS::DBInstance
    DeletionPolicy: Delete
    UpdateReplacePolicy: Delete
    Properties:
      DBInstanceIdentifier: !Sub '${{AWS::StackName}}-sqlserver'
      Engine: sqlserver-ex
      LicenseModel: license-included
      DBInstanceClass: !Ref RdsClass
      AllocatedStorage: '20'
      StorageType: gp2
      MasterUsername: anthonygala
      MasterUserPassword: !Ref SqlPassword
      PubliclyAccessible: false
      MultiAZ: false
      BackupRetentionPeriod: 0
      DeletionProtection: false
      EnablePerformanceInsights: false
      DBSubnetGroupName: !Ref RdsSubnets
      VPCSecurityGroups: [!GetAtt RdsSG.GroupId]
  # ---------- Amazon EC2 + EBS (todas las instancias en paralelo) ----------
""" + instance("Mongo", "ec2-mongodb", "t3.small", 20, 20, "MongoSG",
               userdata(mongo, ["MONGO_PASS='${MongoPassword}'"], "mongo.sh")) \
    + instance("Master", "k8s-master", "t3.medium", 10, 20, "ClusterSG",
               userdata(master, ["DOCKER_USER='${DockerUser}' TAG='${ImageTag}' REGION='${AWS::Region}' RDS_ID='${AWS::StackName}-sqlserver' MONGO_IP=10.40.1.20",
                                 "SQL_PASS='${SqlPassword}' MONGO_PASS='${MongoPassword}' K3S_TOKEN='${ClusterToken}' K3S_VERSION='${K3sVersion}'"], "master.sh")) \
    + "".join(worker(*w) for w in WORKERS) + """Outputs:
  Frontend: {Value: !Sub 'http://${NodeFrontend.PublicIp}:30000'}
  SwaggerBackend1: {Value: !Sub 'http://${NodeBackend1.PublicIp}:30001/swagger-ui.html'}
  SwaggerBackend2: {Value: !Sub 'http://${NodeBackend2.PublicIp}:30002/docs'}
  PrometheusTargets: {Value: !Sub 'http://${NodeObservability.PublicIp}:30090/targets'}
  Grafana: {Value: !Sub 'http://${NodeObservability.PublicIp}:30300', Description: usuario admin y clave SqlPassword}
  MasterSSH: {Value: !Sub 'ssh ubuntu@${Master.PublicIp}', Description: Luego ejecutar avsa-estado y avsa-demo}
  CompassUri: {Value: !Sub 'mongodb://admin:${MongoPassword}@${Master.PublicIp}:27017/?authSource=admin&directConnection=true', Description: Pegar tal cual en MongoDB Compass}
  SsmsServidor: {Value: !Sub '${Master.PublicIp},1433', Description: Server name en SSMS}
  SsmsLogin: {Value: anthonygala}
  SsmsClave: {Value: !Ref SqlPassword, Description: Clave de SSMS y de Grafana (usuario admin)}
  MovilApiUrl: {Value: !Sub 'EXPO_PUBLIC_API_URL=http://${NodeBackend1.PublicIp}:30001', Description: Linea 1 del .env de la app movil}
  MovilAuthUrl: {Value: !Sub 'EXPO_PUBLIC_AUTH_ENDPOINT=http://${NodeBackend1.PublicIp}:30001/api/auth/login', Description: Linea 2 del .env de la app movil}
  RdsEndpoint: {Value: !Sub '${Rds.Endpoint.Address}:1433'}
  MongoPrivado: {Value: !Sub '${Mongo.PrivateIp}:27017'}
"""
print(f"Plantilla: {len(template.encode())}/{TEMPLATE_LIMIT} bytes")
assert len(template.encode()) < TEMPLATE_LIMIT
(ROOT / "cloudformation.yaml").write_text(template, encoding="utf-8", newline="\n")
