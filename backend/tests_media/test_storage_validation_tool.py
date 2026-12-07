import importlib.util
from pathlib import Path
from app.image_manager.storage import StorageConfig
from test_storage_races import MemoryTransport

spec=importlib.util.spec_from_file_location('validate_storage',Path(__file__).resolve().parents[2]/'tools/validate_storage.py')
validation=importlib.util.module_from_spec(spec);spec.loader.exec_module(validation)


def test_validation_harness_runs_against_offline_transport_and_uses_isolated_prefix(tmp_path):
    transports=[]
    def factory(config):
        transport=MemoryTransport();transport.config=config;transport.close=lambda:None
        confirm=transport.confirm
        def confirm_missing(key,*args,**kwargs):
            from app.image_manager.storage import StorageError
            if key not in transport.objects:raise StorageError('NoSuchKey')
            return confirm(key,*args,**kwargs)
        transport.confirm=confirm_missing;transports.append(transport);return transport
    report=validation.run_validation(StorageConfig('offline-bucket','offline-region'),tmp_path,factory=factory)
    assert report['status']=='PASSED' and len(report['cases'])==4 and not report['gpu_used']
    assert '-validation-' in report['prefix'] and report['attempt_count']==2
    assert len(transports[0].objects)==1 and '/tombstones/' in next(iter(transports[0].objects))
