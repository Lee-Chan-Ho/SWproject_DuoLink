"""Private versioned S3 transport. Configuration is server-owned; no bucket creation or public URLs."""
from __future__ import annotations
import base64
from dataclasses import dataclass
import hashlib
import os
import re
from urllib.parse import urlsplit

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError,ClientError


class StorageError(Exception):
    def __init__(self,code,*,retryable=False,uncertain=False):
        self.code,self.retryable,self.uncertain=code,retryable,uncertain
        super().__init__(code)


@dataclass(frozen=True)
class StorageConfig:
    bucket: str
    region: str
    endpoint_url: str | None = None
    prefix: str = 'duolink-private'
    encryption: str = 'AES256'

    def __post_init__(self):
        if not re.fullmatch(r'[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]',self.bucket): raise ValueError('Invalid storage bucket')
        if not re.fullmatch(r'[A-Za-z0-9_-]+',self.prefix): raise ValueError('Invalid storage prefix')
        if self.endpoint_url:
            url=urlsplit(self.endpoint_url)
            local=url.hostname in ('localhost','127.0.0.1','::1')
            if url.scheme!='https' and not (local and url.scheme=='http'): raise ValueError('Remote S3 endpoint requires HTTPS')
            if url.username or url.password or url.path not in ('','/') or url.query or url.fragment: raise ValueError('Endpoint must be an origin')
        if self.encryption not in ('AES256',): raise ValueError('Unsupported storage encryption')

    @classmethod
    def from_environment(cls):
        if os.getenv('DUOLINK_STORAGE')!='s3': raise StorageError('STORAGE_NOT_CONFIGURED')
        return cls(bucket=os.environ['DUOLINK_S3_BUCKET'],region=os.environ['DUOLINK_S3_REGION'],
            endpoint_url=os.getenv('DUOLINK_S3_ENDPOINT') or None,prefix=os.getenv('DUOLINK_S3_PREFIX','duolink-private'))


class S3Storage:
    def __init__(self,config:StorageConfig,client=None):
        self.config=config
        self.client=client or boto3.client('s3',region_name=config.region,endpoint_url=config.endpoint_url,
            config=Config(signature_version='s3v4',retries={'total_max_attempts':1},connect_timeout=10,read_timeout=30))

    def _call(self,method,**kwargs):
        try: return getattr(self.client,method)(Bucket=self.config.bucket,**kwargs)
        except ClientError as error:
            code=error.response.get('Error',{}).get('Code','S3_ERROR')
            status=error.response.get('ResponseMetadata',{}).get('HTTPStatusCode',0)
            transient=code in ('SlowDown','Throttling','RequestTimeout','InternalError','ServiceUnavailable') or status>=500
            raise StorageError(code,retryable=transient,uncertain=transient and method in ('put_object','delete_object')) from error
        except BotoCoreError as error: raise StorageError(type(error).__name__,retryable=True,uncertain=method in ('put_object','delete_object')) from error

    def check_private(self):
        block=self._call('get_public_access_block').get('PublicAccessBlockConfiguration',{})
        if not all(block.get(key) for key in ('BlockPublicAcls','IgnorePublicAcls','BlockPublicPolicy','RestrictPublicBuckets')):
            raise StorageError('PRIVATE_BUCKET_POLICY_REQUIRED')
        if self._call('get_bucket_versioning').get('Status')!='Enabled': raise StorageError('BUCKET_VERSIONING_REQUIRED')

    def _key(self,key):
        if not key.startswith(self.config.prefix+'/') or any(part in ('','.', '..') for part in key.split('/')) or '\\' in key:
            raise StorageError('REMOTE_KEY_OUTSIDE_NAMESPACE')
        return key

    def put(self,key,data,content_type):
        key=self._key(key); sha=hashlib.sha256(data).hexdigest()
        result=self._call('put_object',Key=key,Body=data,ContentType=content_type,ServerSideEncryption=self.config.encryption,
            ChecksumSHA256=base64.b64encode(bytes.fromhex(sha)).decode(),Metadata={'sha256':sha})
        version=result.get('VersionId')
        if not version or version=='null': raise StorageError('VERSION_CONFIRMATION_REQUIRED',uncertain=True)
        self.confirm(key,sha,len(data),version)
        return version

    def confirm(self,key,sha,size,version=None):
        args={'Key':self._key(key)}
        if version: args['VersionId']=version
        head=self._call('head_object',**args)
        if head.get('Metadata',{}).get('sha256')!=sha or head.get('ContentLength')!=size: raise StorageError('REMOTE_CONTENT_MISMATCH')
        if not head.get('VersionId') or head.get('VersionId')=='null': raise StorageError('VERSION_CONFIRMATION_REQUIRED')
        return head['VersionId']

    def read(self,key,sha,*,version=None,limit=32*1024*1024):
        args={'Key':self._key(key)}
        if version: args['VersionId']=version
        result=self._call('get_object',**args); stream=result['Body']
        try: data=stream.read(limit+1)
        finally: stream.close()
        if len(data)>limit or hashlib.sha256(data).hexdigest()!=sha: raise StorageError('REMOTE_CONTENT_MISMATCH')
        return data

    def erase_versions(self,key):
        key=self._key(key); args={'Prefix':key}
        while True:
            page=self._call('list_object_versions',**args)
            for item in page.get('Versions',[])+page.get('DeleteMarkers',[]):
                if item['Key']==key: self._call('delete_object',Key=key,VersionId=item['VersionId'])
            if not page.get('IsTruncated'): break
            args.update(KeyMarker=page['NextKeyMarker'],VersionIdMarker=page['NextVersionIdMarker'])

    def close(self): self.client.close()
